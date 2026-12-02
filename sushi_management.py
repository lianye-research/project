import tkinter as tk
from decimal import Decimal, InvalidOperation
from tkinter import messagebox, ttk

import pymysql

from sushi_widgets import make_table


class ManagementPage(ttk.Frame):
    """A searchable list and a form for editing one selected record."""

    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.fields = {column: tk.StringVar(self) for column in self.columns}
        self.search_field = tk.StringVar(self, self.default_search)
        self.search_term = tk.StringVar(self)
        self.count = tk.StringVar(self)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        listing = ttk.Frame(self, padding=18, style="Panel.TFrame")
        listing.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        listing.columnconfigure(0, weight=1)
        listing.rowconfigure(2, weight=1)
        ttk.Label(listing, text=self.list_title, style="Section.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Label(listing, textvariable=self.count, style="Muted.TLabel").grid(
            row=0, column=1, sticky="e")

        search = ttk.Frame(listing, style="Panel.TFrame")
        search.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(14, 12))
        search.columnconfigure(1, weight=1)
        ttk.Combobox(search, state="readonly", width=10, values=self.headings,
                     textvariable=self.search_field).grid(row=0, column=0, sticky="w")
        term = ttk.Entry(search, width=12, textvariable=self.search_term)
        term.grid(row=0, column=1, sticky="ew", padx=6)
        term.bind("<Return>", lambda event: self.app.action(self.refresh)())
        ttk.Button(search, text="Search", command=app.action(self.refresh)).grid(row=0, column=2)
        ttk.Button(search, text="Reset", command=app.action(self.reset)).grid(
            row=0, column=3, padx=(4, 0))

        wrapper, self.tree = make_table(listing, self.headings, self.widths, height=8)
        wrapper.grid(row=2, column=0, columnspan=2, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self.show_selection)
        ttk.Button(listing, text=self.report_label,
                   command=app.action(getattr(app, self.report_method))).grid(
                       row=3, column=0, columnspan=2, sticky="w", pady=(12, 0))

        form = ttk.Frame(self, padding=18, style="Panel.TFrame")
        form.grid(row=0, column=1, sticky="ns")
        form.columnconfigure(1, weight=1)
        ttk.Label(form, text=self.form_title, style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        for row, (column, heading) in enumerate(zip(self.columns, self.headings), start=1):
            if column == "customer_number":
                continue
            ttk.Label(form, text=heading, style="Panel.TLabel").grid(
                row=row, column=0, sticky="w", padx=(0, 10), pady=5)
            if column == "available":
                widget = ttk.Combobox(form, textvariable=self.fields[column], state="readonly",
                                      values=("Available", "Sold out"), width=18)
            else:
                widget = ttk.Entry(form, textvariable=self.fields[column], width=20,
                                   state="readonly" if row == 1 else "normal")
            widget.grid(row=row, column=1, sticky="ew", pady=5)

        actions = ttk.Frame(form, style="Panel.TFrame")
        actions.grid(row=len(self.columns) + 1, column=0, columnspan=2, sticky="ew", pady=(14, 0))
        actions.columnconfigure((0, 1), weight=1)
        self.add_button = ttk.Button(actions, text=self.add_label, style="Accent.TButton",
                                     command=app.action(self.add_record))
        self.add_button.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.update_button = ttk.Button(actions, text="Update", command=app.action(self.update_record))
        self.update_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        ttk.Button(actions, text="Clear", command=self.clear).grid(
            row=1, column=0, sticky="ew", padx=(0, 4), pady=(8, 0))
        self.delete_button = ttk.Button(actions, text="Delete", style="Danger.TButton",
                                        command=app.action(self.delete_record))
        self.delete_button.grid(row=1, column=1, sticky="ew", padx=(4, 0), pady=(8, 0))
        self.clear()

    def clear(self):
        self.tree.selection_remove(*self.tree.selection())
        for column, variable in self.fields.items():
            variable.set("Available" if column == "available" else "")
        self.add_button.state(["!disabled"])
        self.update_button.state(["disabled"])
        self.delete_button.state(["disabled"])

    def show_selection(self, event=None):
        selected = self.tree.selection()
        if not selected:
            return
        values = self.tree.item(selected[0], "values")
        for column, value in zip(self.columns, values):
            self.fields[column].set(value)
        self.add_button.state(["disabled"])
        self.update_button.state(["!disabled"])
        self.delete_button.state(["!disabled"])

    def reset(self):
        self.search_field.set(self.default_search)
        self.search_term.set("")
        self.refresh()

    def refresh(self, select_id=None):
        sql = self.select_sql
        args = ()
        keyword = self.search_term.get().strip()
        if keyword:
            # The dropdown selects from fixed SQL expressions; the text stays a parameter.
            column = self.search_columns[self.search_field.get()]
            sql += f" WHERE LOCATE(%s, CAST({column} AS CHAR)) > 0"
            args = (keyword,)
        sql += " ORDER BY " + self.columns[0]
        with self.app.connect_db() as con, con.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()

        selection = self.tree.selection()
        if select_id is None and selection:
            select_id = selection[0]
        self.clear()
        self.tree.delete(*self.tree.get_children())
        for row in rows:
            # Use the permanent key for edits when a customer number is issued again.
            self.tree.insert("", "end", iid=str(row[0]), values=row[1:])
        self.count.set(f"{len(rows)} {'record' if len(rows) == 1 else 'records'}")
        if select_id is not None and self.tree.exists(str(select_id)):
            item = str(select_id)
            self.tree.selection_set(item)
            self.tree.focus(item)
            self.tree.see(item)
            self.show_selection()

    def add_record(self):
        values = self.form_values()
        with self.app.connect_db() as con, con.cursor() as cur:
            try:
                cur.execute(self.insert_sql, values)
            except pymysql.IntegrityError as error:
                if error.args[0] == 1062:
                    raise ValueError(self.duplicate_message) from None
                raise
            new_id = cur.lastrowid
            con.commit()
        self.search_term.set("")
        self.refresh(select_id=new_id)

    def selected_id(self):
        selected = self.tree.selection()
        if not selected:
            raise ValueError(f"Select a {self.record_name} in the list first.")
        return int(selected[0])

    def update_record(self):
        record_id = self.selected_id()
        values = self.form_values()
        with self.app.connect_db() as con, con.cursor() as cur:
            try:
                cur.execute(self.update_sql, (*values, record_id))
            except pymysql.IntegrityError as error:
                if error.args[0] == 1062:
                    raise ValueError(self.duplicate_message) from None
                raise
            if cur.rowcount == 0:
                # MySQL also reports zero when the submitted values match the saved ones.
                cur.execute(self.exists_sql, (record_id,))
                if cur.fetchone() is None:
                    raise ValueError("This record was removed. Reset the list to refresh it.")
            con.commit()
        self.refresh()

    def delete_record(self):
        record_id = self.selected_id()
        number, name = self.tree.item(str(record_id), "values")[:2]
        if not messagebox.askyesno("Delete record", f'Delete {self.record_name} "{name}" (#{number})?',
                                   parent=self):
            return
        with self.app.connect_db() as con, con.cursor() as cur:
            try:
                cur.execute(self.delete_sql, (record_id,))
            except pymysql.IntegrityError as error:
                if error.args[0] == 1451:
                    raise ValueError(self.linked_message) from None
                raise
            removed = cur.rowcount
            con.commit()
        self.clear()
        self.refresh()
        if not removed:
            raise ValueError(f'The selected {self.record_name} "{name}" was already deleted.')


class CustomerPage(ManagementPage):
    list_title = "Customer directory"
    form_title = "Customer details"
    add_label = "Add customer"
    report_label = "Order history"
    report_method = "order_history"
    record_name = "customer"
    columns = ("customer_number", "customer_name", "table_number")
    headings = ("ID", "Name", "Table")
    widths = (56, 180, 68)
    default_search = "Name"
    search_columns = dict(zip(headings, columns))
    select_sql = "SELECT customer_id AS row_id, customer_number, customer_name, table_number FROM customer"
    insert_sql = "INSERT INTO customer (customer_name, table_number) VALUES (%s, %s)"
    update_sql = "UPDATE customer SET customer_name=%s, table_number=%s WHERE customer_id=%s"
    exists_sql = "SELECT 1 FROM customer WHERE customer_id=%s"
    delete_sql = "DELETE FROM customer WHERE customer_id=%s"
    duplicate_message = "A customer with this ID already exists."
    linked_message = "This customer has order history. You can update their details instead."

    def form_values(self):
        name = self.fields["customer_name"].get().strip()
        if not name or len(name) > 80:
            raise ValueError("Enter a customer name of 1 to 80 characters.")
        try:
            table_number = int(self.fields["table_number"].get())
        except ValueError:
            table_number = 0
        if not 1 <= table_number <= 2147483647:
            raise ValueError("Enter a positive whole number for the table.")
        return name, table_number


class MenuPage(ManagementPage):
    list_title = "Dishes"
    form_title = "Dish details"
    add_label = "Add dish"
    report_label = "Sales by dish"
    report_method = "sales_report"
    record_name = "dish"
    columns = ("food_id", "food_name", "food_type", "price", "available")
    headings = ("ID", "Name", "Type", "Price", "Availability")
    widths = (45, 142, 84, 58, 94)
    default_search = "Name"
    search_columns = dict(zip(headings, columns))
    search_columns["Availability"] = "IF(available, 'Available', 'Sold out')"
    select_sql = ("SELECT food_id AS row_id, food_id, food_name, food_type, price, "
                  "IF(available, 'Available', 'Sold out') FROM food")
    insert_sql = "INSERT INTO food (food_name, food_type, price, available) VALUES (%s, %s, %s, %s)"
    update_sql = "UPDATE food SET food_name=%s, food_type=%s, price=%s, available=%s WHERE food_id=%s"
    exists_sql = "SELECT 1 FROM food WHERE food_id=%s"
    delete_sql = "DELETE FROM food WHERE food_id=%s"
    duplicate_message = "A dish with this name and type already exists. Select it to update it."
    linked_message = "This dish is on a saved order. Set it to Sold out to stop new orders."

    def form_values(self):
        name = self.fields["food_name"].get().strip()
        kind = self.fields["food_type"].get().strip()
        if not name or len(name) > 100 or not kind or len(kind) > 50:
            raise ValueError("Enter a dish name (1–100 characters) and type (1–50 characters).")
        try:
            price = Decimal(self.fields["price"].get())
            if not price.is_finite() or not 0 <= price <= Decimal("999999.99") or price != round(price, 2):
                raise InvalidOperation
        except InvalidOperation:
            raise ValueError("Enter a nonnegative price with up to two decimal places.") from None
        return name, kind, price, self.fields["available"].get() == "Available"

