from decimal import Decimal
from tkinter import messagebox, ttk

from sushi_widgets import make_table


def open_table_checkout(app):
    window, frame = app.report_window("Table checkout", "570x440")
    frame.rowconfigure(3, weight=1)
    tables = ()
    bill = ()
    table_number = None
    total = Decimal("0.00")

    bar = ttk.Frame(frame, style="Panel.TFrame")
    bar.grid(row=1, column=0, sticky="ew", pady=(0, 8))
    bar.columnconfigure(1, weight=1)
    if app.staff:
        ttk.Label(bar, text="Unpaid tables", style="Panel.TLabel").grid(row=0, column=0, sticky="w")
        selector = ttk.Combobox(bar, state="readonly", width=26)
        selector.grid(row=0, column=1, sticky="ew", padx=8)
    else:
        ttk.Label(bar, text=f"Table {app.table_number}", style="Total.TLabel").grid(row=0, column=0)

    summary = ttk.Label(frame, style="Panel.TLabel")
    summary.grid(row=2, column=0, sticky="w", pady=(2, 6))
    area, orders = make_table(frame, ("Order", "Pieces", "Amount"), (100, 85, 120), height=5)
    area.grid(row=3, column=0, sticky="nsew")
    if not app.staff and app.order_page.cart:
        ttk.Label(frame, text="Items still in your cart are not included.", style="Muted.TLabel").grid(
            row=4, column=0, sticky="w", pady=(6, 0))

    footer = ttk.Frame(frame, style="Panel.TFrame")
    footer.grid(row=5, column=0, sticky="ew", pady=(12, 0))
    footer.columnconfigure(0, weight=1)
    amount = ttk.Label(footer, text="Total due  0.00", style="Total.TLabel")
    amount.grid(row=0, column=0, sticky="w")

    def load_bill(event=None):
        nonlocal table_number, bill, total
        pay.state(["disabled"])
        bill = ()
        total = Decimal("0.00")
        amount.configure(text="Total due  0.00")
        orders.delete(*orders.get_children())
        if app.staff:
            index = selector.current()
            table_number = tables[index][0] if index >= 0 else None
        else:
            table_number = app.table_number
        if table_number is None:
            summary.configure(text="Choose a table." if tables else "No tables have unpaid orders.")
            return
        summary.configure(text=f"Unpaid orders for table {table_number}")
        bill = app.table_bill(table_number)
        for order_id, number, pieces, charge in bill:
            orders.insert("", "end", iid=str(order_id), values=(number, pieces, f"{charge:.2f}"))
            total += charge
        amount.configure(text=f"Total due  {total:.2f}")
        if bill:
            pay.state(["!disabled"])
        else:
            summary.configure(text=f"Table {table_number} has no unpaid orders.")

    def refresh():
        nonlocal tables
        if app.staff:
            tables = app.unpaid_tables()
            selector.configure(values=[
                f"Table {seat}   ·   {count} {'order' if count == 1 else 'orders'}   ·   {balance:.2f}"
                for seat, count, balance in tables
            ])
            selector.set("")
            for index, (seat, _, _) in enumerate(tables):
                if table_number is None or seat == table_number:
                    selector.current(index)
                    break
        load_bill()

    def confirm_payment():
        if not bill:
            return
        if app.staff:
            question = f"Confirm receipt of {total:.2f} for table {table_number}?"
        else:
            question = f"Confirm you have paid {total:.2f} for table {table_number}?"
        if not messagebox.askyesno("Confirm payment", question, default="no", parent=window):
            return
        if not app.settle_table(table_number, bill):
            messagebox.showwarning("Bill changed", "Review the updated bill before confirming payment.",
                                   parent=window)
            refresh()
            return
        messagebox.showinfo("Payment recorded", f"Table {table_number} paid {total:.2f}.", parent=window)
        window.destroy()

    ttk.Button(bar, text="Refresh", command=app.action(refresh)).grid(row=0, column=2, sticky="e")
    pay = ttk.Button(footer, text="Record payment" if app.staff else "Check out", style="Accent.TButton",
                     command=app.action(confirm_payment), state="disabled")
    pay.grid(row=0, column=1)
    if app.staff:
        selector.bind("<<ComboboxSelected>>", app.action(load_bill))
    window.bind("<Escape>", lambda event: window.destroy())
    try:
        refresh()
    except Exception:
        window.destroy()
        raise
    window.grab_set()
