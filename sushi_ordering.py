import argparse
import hashlib
import hmac
import os
import secrets
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk

import pymysql

from sushi_checkout import open_table_checkout
from sushi_customer_order import OrderPage
from sushi_login import LoginPage
from sushi_management import CustomerPage, MenuPage
from sushi_widgets import INK, apply_style, make_table


DISPATCH_SECONDS = 2
DELIVERY_SECONDS = 8
MAX_TABLE_NUMBER = 2_147_483_647  # table_number is a signed MySQL INT.
PASSWORD_HASH_ROUNDS = 600_000


class SushiOrdering:
    def __init__(self, root, staff=False, *, table_number=None):
        if table_number is not None and (type(table_number) is not int or not 1 <= table_number <= MAX_TABLE_NUMBER):
            raise ValueError(f"Use a table number from 1 to {MAX_TABLE_NUMBER}.")
        self.root = root
        self.table_number = table_number
        self.password = os.getenv("MYSQL_PASSWORD")
        self.setup_user = os.getenv("SUSHI_SETUP_USER", "root")
        self.menu_poll_id = None
        self.sans, self.serif = apply_style(root)
        width = min(1180, root.winfo_screenwidth() - 48)
        height = min(740, root.winfo_screenheight() - 85)
        large_text = float(root.tk.call("tk", "scaling")) >= 2.4
        self.workspace_geometry = f"{width}x{height}"
        self.workspace_minimum = (min(1024 if large_text else 900, width), min(640 if large_text else 580, height))
        self.workspace_maximized = False
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        self.show_login(prefer_staff=staff)

    def clear_screen(self):
        if self.menu_poll_id is not None:
            self.root.after_cancel(self.menu_poll_id)
            self.menu_poll_id = None
        # Includes open receipts and staff report windows from the previous session.
        for child in self.root.winfo_children():
            child.destroy()
        self.active_page = self.order_page = None
        self.pages = {}
        self.navigation = {}

    def show_login(self, prefer_staff=False):
        self.clear_screen()
        self.staff = False
        self.guest_name = ""
        if self.root.state() == "zoomed":
            self.root.state("normal")
        self.root.minsize(1, 1)
        self.root.geometry("")  # Let each sign-in form request the space it needs.
        self.root.title("Sushi House | Sign in")
        login = LoginPage(self.root, self, prefer_staff=prefer_staff)
        login.grid(row=0, column=0, rowspan=2, sticky="nsew")

    def enter_guest(self, name):
        name = name.strip()
        if self.table_number is None:
            raise ValueError("Ask the administrator to set this device's table first.")
        if not 1 <= len(name) <= 80:
            raise ValueError("Enter your name, up to 80 characters.")
        self.guest_name = name
        self.open_workspace(staff=False)

    def admin_register(self, username, password, setup_password):
        username = username.strip()
        if not 1 <= len(username) <= 64 or not 8 <= len(password) <= 256:
            raise ValueError("Use a username of 1–64 characters and a password of 8–256 characters.")
        if not setup_password:
            raise ValueError("Enter the MySQL setup password to authorize this administrator.")
        try:
            con = self.database_connection(self.setup_user, setup_password)
        except pymysql.OperationalError as error:
            if error.args[0] == 1045:
                raise ValueError("The MySQL setup password was not accepted.") from None
            raise
        with con, con.cursor() as cur:
            salt = secrets.token_bytes(16)
            digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_HASH_ROUNDS)
            encoded = f"pbkdf2_sha256${PASSWORD_HASH_ROUNDS}${salt.hex()}${digest.hex()}"
            try:
                cur.execute("INSERT INTO sushi_admin (username, password_hash) VALUES (%s, %s)", (username, encoded))
            except pymysql.IntegrityError as error:
                if error.args[0] == 1062:
                    raise ValueError("That administrator username is already registered.") from None
                raise
            con.commit()
        if self.setup_user == os.getenv("MYSQL_USER", "root"):
            self.password = setup_password

    def admin_sign_in(self, username, password):
        username = username.strip()
        if not 1 <= len(username) <= 64 or not 1 <= len(password) <= 256:
            raise ValueError("Enter your administrator username and password.")
        with self.connect_db() as con, con.cursor() as cur:
            cur.execute("SELECT password_hash FROM sushi_admin WHERE username=%s", (username,))
            row = cur.fetchone()
        if row:
            algorithm, rounds, salt, expected = row[0].split("$")
            if algorithm == "pbkdf2_sha256" and rounds == str(PASSWORD_HASH_ROUNDS):
                got = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
                if hmac.compare_digest(got.hex(), expected):
                    self.open_workspace(staff=True)
                    return
        raise ValueError("The administrator username or password is incorrect.")

    def open_workspace(self, *, staff):
        self.clear_screen()
        self.staff = staff
        self.root.minsize(*self.workspace_minimum)
        self.root.geometry(self.workspace_geometry)
        if self.workspace_maximized:
            self.root.state("zoomed")
        self.root.title("Sushi House | Staff" if staff else f"Sushi House | Table {self.table_number}")
        self.build_header()
        body = ttk.Frame(self.root, padding=(18, 14, 18, 16))
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        footer = ttk.Frame(self.root, padding=(18, 0, 18, 8))
        footer.grid(row=2, column=0, sticky="ew")
        if staff:
            self.pages = {"customers": CustomerPage(body, self), "menu": MenuPage(body, self)}
            first = "customers"
            self.table_label = ttk.Label(footer)
            self.table_label.pack(side="left")
            self.update_table_label()
            ttk.Button(footer, text="Set device table", command=self.set_device_table).pack(side="left", padx=8)
            ttk.Button(footer, text="Sign out", command=self.logout).pack(side="right")
        else:
            self.order_page = OrderPage(body, self)
            self.pages = {"order": self.order_page}
            first = "order"
        ttk.Button(footer, text="Table checkout", style="Accent.TButton",
                   command=self.action(lambda: open_table_checkout(self))).pack(side="right", padx=5)
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")
        self.switch_page(first, refresh=False)
        try:
            self.open_session()
        except (pymysql.MySQLError, ValueError):
            self.show_login(prefer_staff=staff)
            raise

    def update_table_label(self):
        self.table_label.configure(text=f"Table {self.table_number}" if self.table_number else "Table not set")

    def set_device_table(self):
        if self.staff:
            number = simpledialog.askinteger("Device table", "Table number for this device:",
                                             initialvalue=self.table_number or 1, minvalue=1,
                                             maxvalue=MAX_TABLE_NUMBER, parent=self.root)
            if number is not None:
                self.table_number = number
                self.update_table_label()

    def logout(self):
        if self.order_page is not None and self.order_page.cart:
            if not messagebox.askyesno("Leave order?", "Discard this draft and return to sign in?",
                                       default="no", parent=self.root):
                return
        self.workspace_maximized = self.root.state() == "zoomed"
        if not self.workspace_maximized:
            self.workspace_geometry = f"{self.root.winfo_width()}x{self.root.winfo_height()}"
        self.show_login(prefer_staff=self.table_number is None)

    def build_header(self):
        bar = tk.Frame(self.root, bg=INK, height=98)
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_propagate(False)
        bar.columnconfigure(0, weight=1)
        bar.rowconfigure(0, weight=1)
        block = tk.Frame(bar, bg=INK)
        block.grid(row=0, column=0, sticky="w", padx=24)
        brand = tk.Frame(block, bg=INK)
        brand.pack(anchor="w")
        tk.Frame(brand, bg="#EF9773", width=24, height=3).pack(side="left", padx=(0, 8))
        tk.Label(brand, text="SUSHI HOUSE", font=(self.sans, 9, "bold"), fg="#E1DAC7",
                 bg=INK).pack(side="left")
        self.title = tk.Label(block, font=(self.serif, 23, "bold"), fg="#FFFCF4", bg=INK)
        self.title.pack(anchor="w")
        if self.staff:
            tabs = tk.Frame(bar, bg=INK)
            tabs.grid(row=0, column=1, padx=20)
            for key, label in (("customers", "Customers"), ("menu", "Menu management")):
                button = tk.Button(tabs, text=label, relief="flat", borderwidth=0, padx=14, pady=7,
                                   font=(self.sans, 10), cursor="hand2",
                                   activebackground="#D8DFD1", activeforeground=INK,
                                   command=self.action(lambda page=key: self.switch_page(page)))
                button.pack(side="left", padx=3)
                self.navigation[key] = button
        else:
            photo = Path(__file__).with_name("sushi_counter.png")
            if photo.is_file():
                self.header_photo = tk.PhotoImage(file=str(photo))
                tk.Label(bar, image=self.header_photo, bg=INK, borderwidth=0).grid(row=0, column=1, sticky="e")

    def switch_page(self, key, refresh=True):
        titles = {"order": f"Order at table {self.table_number}", "customers": "Customer records",
                  "menu": "Menu management"}
        self.active_page = self.pages[key]
        self.active_page.tkraise()
        self.title.configure(text=titles[key])
        for page, button in self.navigation.items():
            button.configure(bg="#F3EDE0" if page == key else "#2C5044",
                             fg=INK if page == key else "#F3EDE0")
        if refresh:
            self.active_page.refresh()

    def open_session(self):
        self.active_page.refresh()
        with self.connect_db() as con, con.cursor() as cur:
            cur.execute("SELECT order_id, delivery_table, TIMESTAMPDIFF(SECOND, ordered_at, NOW()) "
                        "FROM sushi_order WHERE delivery_status='Queued'")
            pending = cur.fetchall()
        for order_id, table_number, elapsed in pending:
            self.start_delivery(order_id, table_number, max(0, elapsed))
        if self.order_page is not None:
            self.menu_poll_id = self.root.after(12000, self.poll_menu)

    def action(self, callback):
        def run(*args):
            try:
                return callback(*args)
            except ValueError as error:
                messagebox.showwarning("Sushi House", str(error), parent=self.root)
            except pymysql.MySQLError as error:
                number = error.args[0] if error.args else None
                if number == 1045:
                    self.password = None
                message = str(error)
                if number in (1049, 1054, 1146):
                    message += "\nRun the current sushi_schema.sql in MySQL Workbench, then reopen the app."
                messagebox.showerror("MySQL", message, parent=self.root)
        return run

    def database_connection(self, user, password):
        return pymysql.connect(host=os.getenv("MYSQL_HOST", "localhost"), port=int(os.getenv("MYSQL_PORT", "3306")),
                               user=user, password=password, database="sushi_ordering",
                               charset="utf8mb4", connect_timeout=5)

    def configure_database(self):
        user = os.getenv("MYSQL_USER", "root")
        password = simpledialog.askstring("Database connection", f"MySQL password for {user}:",
                                          show="*", parent=self.root)
        if password is None:
            return
        try:
            with self.database_connection(user, password):
                self.password = password
        except pymysql.OperationalError as error:
            if error.args[0] == 1045:
                raise ValueError("The MySQL password was not accepted.") from None
            raise
        messagebox.showinfo("Database connection", "This device is connected.", parent=self.root)

    def connect_db(self):
        if self.password is None:
            raise ValueError("Ask staff to open Administrator → Database connection to connect this device.")
        return self.database_connection(os.getenv("MYSQL_USER", "root"), self.password)

    def poll_menu(self):
        # Staff may be editing the menu on a separate computer during service.
        try:
            if self.password is not None:
                order_id = self.order_page.current_order_id
                if order_id is None:
                    self.order_page.refresh(apply_search=False)
                else:
                    self.refresh_delivery_status(order_id)
        except pymysql.MySQLError:
            pass  # Keep the displayed menu; checkout also checks live prices and availability.
        finally:
            if self.order_page is not None:
                self.menu_poll_id = self.root.after(12000, self.poll_menu)

    def start_delivery(self, order_id, table_number, elapsed=0):
        # The database keeps the destination and queue when the application closes.
        if self.order_page is not None and self.order_page.current_order_id == order_id:
            def mark_dispatched():
                if self.order_page is not None:
                    self.order_page.delivery_update(order_id, table_number, "On the way")
            self.root.after(max(0, DISPATCH_SECONDS - elapsed) * 1000, mark_dispatched)
        self.root.after(max(0, DELIVERY_SECONDS - elapsed) * 1000,
                        self.action(self.finish_delivery), order_id, table_number)

    def finish_delivery(self, order_id, table_number):
        try:
            with self.connect_db() as con, con.cursor() as cur:
                cur.execute("UPDATE sushi_order SET delivery_status='Delivered' "
                            "WHERE order_id=%s AND delivery_status='Queued'", (order_id,))
                con.commit()
        except pymysql.OperationalError as error:
            if error.args and error.args[0] in (1205, 1213, 2003, 2006, 2013):
                # A brief outage leaves this ticket queued. Retrying the same update is safe.
                self.root.after(8000, self.action(self.finish_delivery), order_id, table_number)
                return
            raise
        self.refresh_delivery_status(order_id)

    def refresh_delivery_status(self, order_id):
        if self.order_page is None or self.order_page.current_order_id != order_id:
            return
        with self.connect_db() as con, con.cursor() as cur:
            cur.execute("SELECT delivery_table, delivery_status FROM sushi_order WHERE order_id=%s", (order_id,))
            row = cur.fetchone()
        if row is None:
            number = self.order_page.current_order_number
            self.order_page.next_guest()
            self.order_page.menu_note.set(f"Order #{number} was deleted by staff.")
        elif row[1] == "Delivered":
            self.order_page.delivery_update(order_id, row[0], "Delivered")

    def report_window(self, title, geometry):
        window = tk.Toplevel(self.root)
        window.title(title)
        window.geometry(geometry)
        window.transient(self.root)
        frame = ttk.Frame(window, style="Panel.TFrame", padding=18)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        ttk.Label(frame, text=title, style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 10))
        return window, frame

    def unpaid_tables(self):
        if not self.staff:
            raise ValueError("Sign in as an administrator to see other tables.")
        with self.connect_db() as con, con.cursor() as cur:
            cur.execute("SELECT delivery_table, COUNT(*), SUM(bill_total) FROM v_order_bill "
                        "WHERE payment_status='Unpaid' GROUP BY delivery_table ORDER BY delivery_table")
            return tuple(cur.fetchall())

    def check_table_access(self, table_number):
        if type(table_number) is not int or not 1 <= table_number <= MAX_TABLE_NUMBER:
            raise ValueError("Select a table to check out.")
        if not self.staff and (self.order_page is None or table_number != self.table_number):
            raise ValueError("Use the device assigned to this table.")

    @staticmethod
    def read_table_bill(cur, table_number):
        cur.execute("SELECT order_id, order_number, total_pieces, bill_total FROM v_order_bill "
                    "WHERE delivery_table=%s AND payment_status='Unpaid' ORDER BY order_id", (table_number,))
        return tuple(cur.fetchall())

    def table_bill(self, table_number):
        self.check_table_access(table_number)
        with self.connect_db() as con, con.cursor() as cur:
            return self.read_table_bill(cur, table_number)

    def settle_table(self, table_number, expected_rows):
        self.check_table_access(table_number)
        expected_rows = tuple(expected_rows)
        if not expected_rows:
            return False
        with self.connect_db() as con, con.cursor() as cur:
            # Serialize competing confirmations and compare against the bill shown on screen.
            cur.execute("SELECT order_id FROM sushi_order WHERE delivery_table=%s AND payment_status='Unpaid' "
                        "ORDER BY order_id FOR UPDATE", (table_number,))
            locked_ids = tuple(row[0] for row in cur.fetchall())
            if locked_ids != tuple(row[0] for row in expected_rows):
                return False
            if self.read_table_bill(cur, table_number) != expected_rows:
                return False
            cur.execute("UPDATE sushi_order SET payment_status='Paid' "
                        "WHERE delivery_table=%s AND payment_status='Unpaid' AND order_id IN %s",
                        (table_number, locked_ids))
            if cur.rowcount != len(locked_ids):
                return False
            con.commit()
        return True

    def bill_report(self, order_id):
        if not self.staff and (self.order_page is None or self.order_page.current_order_id != order_id):
            raise ValueError("Select your current receipt.")
        with self.connect_db() as con, con.cursor() as cur:
            cur.execute("SELECT customer_name, delivery_table, total_pieces, bill_total, gift, order_number, payment_status "
                        "FROM v_order_bill WHERE order_id=%s", (order_id,))
            bill = cur.fetchone()
            if not bill:
                raise ValueError("Order not found.")
            cur.execute("SELECT food_name, quantity, unit_price, line_total FROM v_order_lines "
                        "WHERE order_id=%s ORDER BY food_name", (order_id,))
            lines = cur.fetchall()
        name, table_number, count, total, gift, number, payment_status = bill
        window, frame = self.report_window(f"Receipt #{number}", "545x370")
        ttk.Label(frame, text=f"{name}   ·   Table {table_number}   ·   {payment_status}", style="Panel.TLabel").grid(
            row=1, column=0, sticky="w", pady=(0, 8))
        area, table = make_table(frame, ("Sushi", "Pieces", "Unit price", "Amount"), (160, 65, 85, 80), 4)
        area.grid(row=2, column=0, sticky="nsew")
        frame.rowconfigure(2, weight=1)
        for dish, quantity, price, subtotal in lines:
            table.insert("", "end", values=(dish, quantity, f"{price:.2f}", f"{subtotal:.2f}"))
        ttk.Label(frame, text=f"{count} pcs  ·  Total {total:.2f}", style="Total.TLabel").grid(
            row=3, column=0, sticky="e", pady=(10, 3))
        ttk.Label(frame, text=f"Gift: {gift or 'None'}", style="Muted.TLabel").grid(row=4, column=0, sticky="e")
        window.grab_set()

    def order_history(self):
        if not self.staff:
            raise ValueError("Sign in as an administrator to view order history.")
        window, frame = self.report_window("Order history", "820x550")
        query = tk.StringVar(window)
        gift = tk.StringVar(window)
        bar = ttk.Frame(frame, style="Panel.TFrame")
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 7))
        ttk.Label(bar, text="Name or order number", style="Panel.TLabel").pack(side="left")
        entry = ttk.Entry(bar, textvariable=query, width=19)
        entry.pack(side="left", padx=6)
        area, orders = make_table(frame, ("Order", "Customer", "Table", "Delivery", "Payment", "Pieces", "Total", "Gift"),
                                  (55, 112, 50, 91, 84, 55, 75, 95), 5)
        area.grid(row=2, column=0, sticky="nsew")
        frame.rowconfigure(2, weight=2)
        ttk.Label(frame, text="Pieces in selected order", style="Panel.TLabel").grid(
            row=3, column=0, sticky="w", pady=(12, 4))
        area, pieces = make_table(frame, ("Slot", "Sushi", "Price paid"), (55, 220, 100), 4)
        area.grid(row=4, column=0, sticky="nsew")
        frame.rowconfigure(4, weight=1)
        controls = ttk.Frame(frame, style="Panel.TFrame")
        controls.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        ttk.Label(controls, text="Gift", style="Panel.TLabel").pack(side="left")
        ttk.Entry(controls, textvariable=gift, width=20).pack(side="left", padx=6)

        def selection():
            if not orders.selection():
                raise ValueError("Select an order first.")
            return int(orders.selection()[0])

        def refresh(event=None, *, select_first=True):
            previous = orders.selection()
            term = query.get().strip()
            with self.connect_db() as con, con.cursor() as cur:
                cur.execute("SELECT order_id, order_number, customer_name, delivery_table, delivery_status, payment_status, total_pieces, "
                            "bill_total, gift FROM v_order_bill WHERE LOCATE(%s, customer_name)>0 "
                            "OR CAST(order_number AS CHAR)=%s ORDER BY order_number DESC", (term, term))
                rows = cur.fetchall()
            orders.delete(*orders.get_children())
            pieces.delete(*pieces.get_children())
            gift.set("")
            delete_button.state(["disabled"])
            for row in rows:
                orders.insert("", "end", iid=str(row[0]), values=row[1:])
            if previous and orders.exists(previous[0]):
                orders.selection_set(previous[0])
            elif rows and select_first:
                orders.selection_set(str(rows[0][0]))

        def show_pieces(event):
            pieces.delete(*pieces.get_children())
            if not orders.selection():
                delete_button.state(["disabled"])
                return
            delete_button.state(["!disabled"])
            order_id = selection()
            gift.set(orders.set(str(order_id), "Gift"))
            with self.connect_db() as con, con.cursor() as cur:
                cur.execute("SELECT p.slot_no, f.food_name, p.unit_price FROM order_piece p "
                            "JOIN food f ON f.food_id=p.food_id WHERE p.order_id=%s ORDER BY p.slot_no", (order_id,))
                for row in cur.fetchall():
                    pieces.insert("", "end", values=row)

        def save_gift():
            order_id = selection()
            value = gift.get().strip()
            if len(value) > 80:
                raise ValueError("Use up to 80 characters for the gift.")
            with self.connect_db() as con, con.cursor() as cur:
                cur.execute("UPDATE sushi_order SET gift=%s WHERE order_id=%s", (value, order_id))
                con.commit()
            refresh()

        def remove_saved_orders(order_ids, *, restart_numbering=False):
            removed = 0
            restarted = False
            with self.connect_db() as con, con.cursor() as cur:
                if restart_numbering:
                    # Checkouts lock this same counter while assigning the receipt number.
                    cur.execute("SELECT last_number FROM sushi_order_counter WHERE counter_id=1 FOR UPDATE")
                    if cur.fetchone() is None:
                        raise ValueError("Run sushi_schema.sql to initialize the order counter.")
                # Use the confirmed IDs, even if a guest checks out while the dialog is open.
                for start in range(0, len(order_ids), 200):
                    batch = order_ids[start:start + 200]
                    cur.execute("SELECT order_id FROM sushi_order WHERE order_id IN %s "
                                "ORDER BY order_id FOR UPDATE", (batch,))
                    existing = tuple(row[0] for row in cur.fetchall())
                    if existing:
                        cur.execute("DELETE FROM order_piece WHERE order_id IN %s", (existing,))
                        cur.execute("DELETE FROM sushi_order WHERE order_id IN %s", (existing,))
                        removed += cur.rowcount
                if restart_numbering:
                    cur.execute("SELECT 1 FROM sushi_order LIMIT 1")
                    if cur.fetchone() is None:
                        cur.execute("UPDATE sushi_order_counter SET last_number=0 WHERE counter_id=1")
                        restarted = True
                con.commit()
            return removed, restarted

        def delete_order():
            order_id = selection()
            number = orders.set(str(order_id), "Order")
            customer = orders.set(str(order_id), "Customer")
            table_number = orders.set(str(order_id), "Table")
            total = orders.set(str(order_id), "Total")
            if not messagebox.askyesno(
                "Delete order",
                f"Permanently delete order #{number} for {customer} (Table {table_number}, total {total})?\n\n"
                "Its receipt and items will be removed from the order history and sales totals.",
                default="no", parent=window,
            ):
                return
            removed, _ = remove_saved_orders((order_id,))
            refresh(select_first=False)
            if not removed:
                raise ValueError(f"Order #{number} was already deleted.")

        def clear_all_orders():
            with self.connect_db() as con, con.cursor() as cur:
                cur.execute("SELECT order_id FROM sushi_order ORDER BY order_id")
                order_ids = tuple(row[0] for row in cur.fetchall())
            if order_ids:
                prompt = (f"Permanently clear all {len(order_ids)} saved orders across all tables?\n\n"
                          "This includes orders outside the current search and removes their receipts and sales. "
                          "When history is empty, the next order will be #1.")
            else:
                prompt = "There are no saved orders. Reset the next order number to 1?"
            if not messagebox.askyesno("Clear all orders", prompt, default="no", parent=window):
                return
            removed, restarted = remove_saved_orders(order_ids, restart_numbering=True)
            query.set("")
            refresh(select_first=False)
            result = "Numbering restarted at 1." if restarted else "New orders were kept. Numbering continues."
            messagebox.showinfo("Clear all orders", f"Orders removed: {removed}. {result}", parent=window)

        ttk.Button(bar, text="Search", command=self.action(refresh)).pack(side="left")
        ttk.Button(bar, text="Clear all orders", style="Danger.TButton",
                   command=self.action(clear_all_orders)).pack(side="right")
        entry.bind("<Return>", self.action(refresh))
        orders.bind("<<TreeviewSelect>>", self.action(show_pieces))
        ttk.Button(controls, text="Save gift", command=self.action(save_gift)).pack(side="left")
        ttk.Button(controls, text="View receipt", style="Accent.TButton",
                   command=self.action(lambda: self.bill_report(selection()))).pack(side="right")
        delete_button = ttk.Button(controls, text="Delete order", style="Danger.TButton",
                                   command=self.action(delete_order))
        delete_button.pack(side="right", padx=6)
        refresh()

    def sales_report(self):
        if not self.staff:
            raise ValueError("Sign in as an administrator to view sales.")
        with self.connect_db() as con, con.cursor() as cur:
            cur.execute("SELECT f.food_name, COUNT(p.food_id), COALESCE(SUM(p.unit_price), 0) "
                        "FROM food AS f LEFT JOIN order_piece AS p ON p.food_id=f.food_id "
                        "GROUP BY f.food_id, f.food_name ORDER BY COUNT(p.food_id) DESC, f.food_id")
            rows = cur.fetchall()
        window, frame = self.report_window("Sales by dish", "520x360")
        area, table = make_table(frame, ("Dish", "Pieces sold", "Sales amount"), (200, 95, 105))
        area.grid(row=1, column=0, sticky="nsew")
        frame.rowconfigure(1, weight=1)
        for dish, count, total in rows:
            table.insert("", "end", values=(dish, count, f"{total:.2f}"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sushi House ordering and management")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--staff", action="store_true", help="open the administrator sign-in page")
    mode.add_argument("--table", type=int, metavar="NUMBER", help="bind the guest device to its dining table")
    options = parser.parse_args()
    if options.table is not None and not 1 <= options.table <= MAX_TABLE_NUMBER:
        parser.error(f"--table must be a whole number from 1 to {MAX_TABLE_NUMBER}")
    root = tk.Tk()
    SushiOrdering(root, staff=options.staff, table_number=options.table)
    root.mainloop()
