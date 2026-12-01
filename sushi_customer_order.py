import tkinter as tk
from decimal import Decimal
from pathlib import Path
from tkinter import messagebox, ttk

from pymysql.err import OperationalError

from sushi_widgets import make_table


MAX_PIECES = 4
DELIVERY_STEPS = {"Queued": 1, "On the way": 2, "Delivered": 3}


class MenuChanged(ValueError):
    """The guest should review the menu again before placing this order."""


class OrderPage(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.search = tk.StringVar(self)
        self.customer_name = tk.StringVar(self)
        self.summary = tk.StringVar(self)
        self.menu_note = tk.StringVar(self)
        self.receipt_title = tk.StringVar(self)
        self.receipt_total = tk.StringVar(self)
        self.delivery_text = tk.StringVar(self)
        self.menu_items = {}
        self.active_search = ""
        self.displayed_menu_rows = None
        self.cart = {}  # Food ID -> (name, unit price when added, quantity)
        self.current_order_id = None
        self.current_order_number = None

        self.columnconfigure(0, weight=3)
        self.columnconfigure(1, weight=2)
        self.rowconfigure(0, weight=1)
        self.build_menu()
        self.build_cart()
        self.build_receipt()
        self.show_cart()

    def build_menu(self):
        panel = ttk.Frame(self, style="Panel.TFrame", padding=16)
        panel.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(3, weight=1)
        ttk.Label(panel, text="Sushi menu", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(panel, text="Search by name or type", style="Muted.TLabel").grid(
            row=1, column=0, sticky="w", pady=(12, 3))
        search_bar = ttk.Frame(panel, style="Panel.TFrame")
        search_bar.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        search_bar.columnconfigure(0, weight=1)
        search_entry = ttk.Entry(search_bar, textvariable=self.search)
        search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        search_entry.bind("<Return>", self.app.action(lambda event: self.refresh()))
        ttk.Button(search_bar, text="Search", command=self.app.action(self.refresh)).grid(row=0, column=1)

        self.dish_images = {}
        for dish, filename in ((("salmon nigiri", "nigiri"), "salmon_nigiri.png"),
                               (("tuna nigiri", "nigiri"), "tuna_nigiri.png"),
                               (("cucumber maki", "maki"), "cucumber_maki.png")):
            try:
                self.dish_images[dish] = tk.PhotoImage(master=panel, file=str(Path(__file__).with_name(filename)))
            except tk.TclError:
                continue
        area, self.menu = make_table(panel, ("Sushi", "Type", "Unit price"), (175, 90, 80), height=5)
        area.grid(row=3, column=0, sticky="nsew")
        ttk.Style(self).configure("Dish.Treeview", rowheight=62)
        self.menu.configure(style="Dish.Treeview", show="tree headings" if self.dish_images else "headings")
        self.menu.column("#0", width=94, minwidth=94, stretch=False)
        self.menu.bind("<<TreeviewSelect>>", lambda event: self.update_add_button())
        ttk.Label(panel, textvariable=self.menu_note, style="Muted.TLabel").grid(
            row=4, column=0, sticky="w", pady=(4, 0))
        self.add_button = ttk.Button(panel, text="Add to order", command=self.app.action(self.add_to_cart))
        self.add_button.grid(row=5, column=0, sticky="e", pady=(6, 0))

    def build_cart(self):
        self.checkout = panel = ttk.Frame(self, style="Panel.TFrame", padding=16)
        panel.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        heading = ttk.Frame(panel, style="Panel.TFrame")
        heading.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(heading, text="Your order", style="Section.TLabel").pack(side="left")
        ttk.Button(heading, text="Next guest", command=self.app.action(self.confirm_next_guest)).pack(side="right")
        area, self.lines = make_table(panel, ("Sushi", "Pieces", "Amount"), (150, 54, 65), height=4)
        area.grid(row=1, column=0, sticky="nsew")
        self.lines.bind("<<TreeviewSelect>>", lambda event: self.update_line_buttons())
        controls = ttk.Frame(panel, style="Panel.TFrame")
        controls.grid(row=2, column=0, sticky="w", pady=(8, 4))
        self.line_buttons = []
        for label, callback in (("− 1", lambda: self.change_quantity(-1)),
                                ("+ 1", lambda: self.change_quantity(1)), ("Remove", self.remove_line)):
            button = ttk.Button(controls, text=label, width=7, command=self.app.action(callback))
            button.pack(side="left", padx=(0, 5))
            self.line_buttons.append(button)
        ttk.Label(panel, textvariable=self.summary, style="Total.TLabel").grid(
            row=3, column=0, sticky="e", pady=(3, 10))
        ttk.Separator(panel).grid(row=4, column=0, sticky="ew")
        guest_fields = ttk.Frame(panel, style="Panel.TFrame")
        guest_fields.grid(row=5, column=0, sticky="ew", pady=12)
        guest_fields.columnconfigure(0, weight=1)
        ttk.Label(guest_fields, text="Your name", style="Panel.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(guest_fields, text="Deliver to", style="Panel.TLabel").grid(row=0, column=1, sticky="w")
        ttk.Entry(guest_fields, textvariable=self.customer_name, width=16).grid(
            row=1, column=0, sticky="ew", padx=(0, 8), pady=(3, 0))
        ttk.Label(guest_fields, text=f"Table {self.app.table_number}", style="Total.TLabel").grid(
            row=1, column=1, sticky="w", pady=(3, 0))
        self.place_button = ttk.Button(panel, text="Place order", style="Accent.TButton",
                                       command=self.app.action(self.place_order))
        self.place_button.grid(row=6, column=0, sticky="ew")

    def build_receipt(self):
        self.receipt = panel = ttk.Frame(self, style="Panel.TFrame", padding=16)
        panel.columnconfigure(0, weight=1)
        ttk.Label(panel, text="Order received", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(panel, textvariable=self.receipt_title, style="Panel.TLabel", wraplength=240).grid(
            row=1, column=0, sticky="w", pady=(14, 3))
        ttk.Label(panel, textvariable=self.receipt_total, style="Panel.TLabel").grid(row=2, column=0, sticky="w")
        ttk.Separator(panel).grid(row=3, column=0, sticky="ew", pady=16)
        ttk.Label(panel, text="Delivery simulation", style="Muted.TLabel").grid(row=4, column=0, sticky="w")
        ttk.Label(panel, textvariable=self.delivery_text, style="Section.TLabel").grid(
            row=5, column=0, sticky="w", pady=(3, 8))
        self.progress = ttk.Progressbar(panel, maximum=3, style="Delivery.Horizontal.TProgressbar")
        self.progress.grid(row=6, column=0, sticky="ew", pady=(0, 16))
        ttk.Button(panel, text="View my receipt", command=self.app.action(self.view_receipt)).grid(
            row=7, column=0, sticky="w")
        ttk.Button(panel, text="Next guest", style="Accent.TButton", command=self.app.action(self.next_guest)).grid(
            row=8, column=0, sticky="w", pady=(12, 0))

    def refresh(self, apply_search=True):
        keyword = self.search.get().strip() if apply_search else self.active_search
        with self.app.connect_db() as con, con.cursor() as cur:
            cur.execute("SELECT food_id, food_name, food_type, price FROM food WHERE available = TRUE "
                        "AND (LOCATE(%s, food_name) > 0 OR LOCATE(%s, food_type) > 0) "
                        "ORDER BY food_name, food_type, food_id", (keyword, keyword))
            rows = tuple(cur.fetchall())
        if rows == self.displayed_menu_rows and keyword == self.active_search:
            return
        self.active_search = keyword
        note = ""
        if not rows:
            note = "No matching sushi." if keyword else "No sushi is available right now."
        self.menu_note.set(note)
        if rows == self.displayed_menu_rows:
            return
        self.displayed_menu_rows = rows
        selection = self.menu.selection()
        scroll_position = self.menu.yview()[0]
        self.menu.delete(*self.menu.get_children())
        self.menu_items.clear()
        for index, (food_id, name, kind, price) in enumerate(rows):
            self.menu_items[food_id] = (name, price)
            image = self.dish_images.get((name.strip().lower(), kind.strip().lower()), "")
            self.menu.insert("", "end", iid=str(food_id), image=image, values=(name, kind, f"{price:.2f}"),
                             tags=("stripe",) if index % 2 else ())
        if rows:
            first = str(rows[0][0])
            self.menu.selection_set(selection[0] if selection and self.menu.exists(selection[0]) else first)
            self.menu.yview_moveto(scroll_position)
        self.update_add_button()

    def piece_count(self):
        return sum(quantity for name, price, quantity in self.cart.values())

    def total(self):
        return sum((price * quantity for name, price, quantity in self.cart.values()), Decimal("0.00"))

    def update_add_button(self):
        enabled = self.menu.selection() and self.current_order_id is None and self.piece_count() < MAX_PIECES
        self.add_button.state(["!disabled"] if enabled else ["disabled"])

    def update_line_buttons(self):
        selected = self.lines.selection()
        for button in self.line_buttons:
            button.state(["!disabled"] if selected else ["disabled"])
        if self.piece_count() >= MAX_PIECES:
            self.line_buttons[1].state(["disabled"])

    def show_cart(self, select_id=None):
        self.lines.delete(*self.lines.get_children())
        for food_id, (name, price, quantity) in self.cart.items():
            self.lines.insert("", "end", iid=str(food_id), values=(name, quantity, f"{price * quantity:.2f}"))
        if select_id in self.cart:
            self.lines.selection_set(str(select_id))
        self.summary.set(f"{self.piece_count()} / {MAX_PIECES} pieces     Total {self.total():.2f}")
        self.update_add_button()
        self.update_line_buttons()
        self.place_button.state(["!disabled"] if self.cart else ["disabled"])

    def add_to_cart(self):
        if self.current_order_id is not None:
            return
        selection = self.menu.selection()
        if not selection:
            raise ValueError("Choose a dish from the menu.")
        if self.piece_count() >= MAX_PIECES:
            raise ValueError("An order holds up to 4 pieces.")
        food_id = int(selection[0])
        name, price = self.menu_items[food_id]
        quantity = 0
        if food_id in self.cart:
            _, previous_price, quantity = self.cart[food_id]
            if previous_price != price:
                raise ValueError(f"The price of {name} changed. Remove it from your order and add it again.")
        self.cart[food_id] = (name, price, quantity + 1)
        self.show_cart(food_id)

    def change_quantity(self, change):
        selection = self.lines.selection()
        if not selection:
            raise ValueError("Choose a dish in your order.")
        food_id = int(selection[0])
        name, price, quantity = self.cart[food_id]
        if change > 0 and self.piece_count() + change > MAX_PIECES:
            raise ValueError("An order holds up to 4 pieces.")
        if quantity + change <= 0:
            del self.cart[food_id]
        else:
            self.cart[food_id] = (name, price, quantity + change)
        self.show_cart(food_id)

    def remove_line(self):
        selection = self.lines.selection()
        if selection:
            del self.cart[int(selection[0])]
            self.show_cart()

    def place_order(self):
        if self.current_order_id is not None:
            return
        count = self.piece_count()
        if not 1 <= count <= MAX_PIECES:
            raise ValueError("Add 1 to 4 pieces to your order.")
        name = self.customer_name.get().strip()
        if not 1 <= len(name) <= 80:
            raise ValueError("Enter your name, up to 80 characters.")
        # Concurrent first orders for the same guest can deadlock while reserving their name.
        for attempt in range(2):
            try:
                order_id, order_number = self.save_order(name)
                break
            except OperationalError as error:
                if attempt or error.args[0] != 1213:
                    raise
            except MenuChanged:
                self.refresh(apply_search=False)
                raise
        self.current_order_id = order_id
        self.current_order_number = order_number
        self.receipt_title.set(f"Order #{order_number} · {name}")
        self.receipt_total.set(f"{count} {'piece' if count == 1 else 'pieces'}     Total {self.total():.2f}")
        self.cart.clear()
        self.show_cart()
        self.checkout.grid_remove()
        self.receipt.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self.delivery_update(order_id, self.app.table_number, "Queued")
        self.app.start_delivery(order_id, self.app.table_number)

    def save_order(self, name):
        table_number = self.app.table_number
        # Uncommitted changes roll back when the connection closes on an error.
        with self.app.connect_db() as con, con.cursor() as cur:
            cur.execute("SELECT customer_id FROM customer WHERE customer_name=%s AND table_number=%s "
                        "ORDER BY customer_id LIMIT 2 FOR UPDATE", (name, table_number))
            matches = cur.fetchall()
            if len(matches) > 1:
                raise ValueError("This table has two guests with that name. Enter a more specific name.")
            if matches:
                customer_id = matches[0][0]
            else:
                cur.execute("INSERT INTO customer (customer_name, table_number) VALUES (%s,%s)",
                            (name, table_number))
                customer_id = cur.lastrowid
            # The database snapshots this customer's table when the order is created.
            cur.execute("INSERT INTO sushi_order (customer_id) VALUES (%s)", (customer_id,))
            order_id = cur.lastrowid
            cur.execute("SELECT order_number FROM sushi_order WHERE order_id=%s", (order_id,))
            order_number = cur.fetchone()[0]
            slot = 1
            for food_id in sorted(self.cart):
                dish, price, quantity = self.cart[food_id]
                cur.execute("SELECT price, available FROM food WHERE food_id=%s FOR SHARE", (food_id,))
                current = cur.fetchone()
                if not current or not current[1]:
                    raise MenuChanged(f"{dish} is sold out. Remove it from your order before continuing.")
                if current[0] != price:
                    raise MenuChanged(f"The price of {dish} changed. Remove it and add it again at the new price.")
                for _ in range(quantity):
                    cur.execute("INSERT INTO order_piece (order_id, slot_no, food_id) VALUES (%s,%s,%s)",
                                (order_id, slot, food_id))
                    slot += 1
            con.commit()
        return order_id, order_number

    def delivery_update(self, order_id, table_number, status):
        if order_id != self.current_order_id or status not in DELIVERY_STEPS:
            return
        step = DELIVERY_STEPS[status]
        if step >= float(self.progress["value"]):
            self.progress["value"] = step
            self.delivery_text.set(f"{status} · Table {table_number}")

    def view_receipt(self):
        if self.current_order_id is not None:
            self.app.bill_report(self.current_order_id)

    def confirm_next_guest(self):
        if self.cart or self.customer_name.get().strip():
            if not messagebox.askyesno("Start a new order?", "Clear this guest's draft and start a new order?",
                                       default="no", parent=self):
                return
        self.next_guest()

    def next_guest(self):
        self.current_order_id = None
        self.current_order_number = None
        self.cart.clear()
        for value in (self.search, self.customer_name, self.receipt_title,
                      self.receipt_total, self.delivery_text):
            value.set("")
        self.progress["value"] = 0
        self.receipt.grid_remove()
        self.checkout.grid()
        self.menu.selection_remove(*self.menu.selection())
        self.menu.yview_moveto(0)
        self.displayed_menu_rows = None
        self.show_cart()
        self.refresh()
