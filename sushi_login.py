from tkinter import ttk

from sushi_widgets import INK, PAPER


class LoginPage(ttk.Frame):
    def __init__(self, parent, app, *, prefer_staff=False):
        super().__init__(parent, padding=12)
        self.app = app
        width = min(self.winfo_pixels("318p"), self.winfo_screenwidth() - 56)
        self.columnconfigure(0, weight=1, minsize=width)
        self.rowconfigure(1, weight=1)

        style = ttk.Style(self)
        style.configure("LoginBrand.TLabel", background=INK, foreground=PAPER,
                        font=(app.serif, 18, "bold"), padding=(18, 8))
        style.configure("Login.TButton", font=(app.sans, 11), padding=(12, 6))
        style.configure("Login.Accent.TButton", font=(app.sans, 11, "bold"), padding=(12, 6))
        ttk.Label(self, text="Sushi House", style="LoginBrand.TLabel").grid(row=0, column=0, sticky="ew")
        card = ttk.Frame(self, style="Panel.TFrame", padding=18)
        card.grid(row=1, column=0, sticky="nsew")
        card.columnconfigure((0, 1), weight=1, uniform="login_tabs")
        self.guest_tab = ttk.Button(card, text="Guest", command=lambda: self.show("guest"))
        self.guest_tab.grid(row=0, column=0, sticky="ew", padx=(0, 3))
        self.admin_tab = ttk.Button(card, text="Administrator", command=lambda: self.show("sign_in"))
        self.admin_tab.grid(row=0, column=1, sticky="ew", padx=(3, 0))
        self.form = ttk.Frame(card, style="Panel.TFrame")
        self.form.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        self.form.columnconfigure(1, weight=1)
        self.fields = {}
        self.password_fields = []
        self.show("sign_in" if prefer_staff else "guest")

    def add_field(self, row, key, label, *, password=False):
        ttk.Label(self.form, text=label, style="Panel.TLabel").grid(
            row=row, column=0, sticky="w", padx=(0, 10), pady=4)
        entry = ttk.Entry(self.form, width=22, font=(self.app.sans, 11), show="*" if password else "")
        entry.grid(row=row, column=1, sticky="ew", pady=4)
        entry.bind("<Return>", self.app.action(self.submit))
        self.fields[key] = entry
        if password:
            self.password_fields.append(entry)
        return entry

    def clear_passwords(self):
        for entry in self.password_fields:
            entry.delete(0, "end")

    def show(self, mode, *, username="", notice=""):
        self.clear_passwords()
        for widget in self.form.winfo_children():
            widget.destroy()
        self.fields.clear()
        self.password_fields.clear()
        self.mode = mode
        self.guest_tab.configure(style="Login.Accent.TButton" if mode == "guest" else "Login.TButton")
        self.admin_tab.configure(style="Login.TButton" if mode == "guest" else "Login.Accent.TButton")
        if mode == "guest":
            table = self.app.table_number
            title = "Guest ordering" if table is None else f"Order at table {table}"
        else:
            title = "Administrator sign-in" if mode == "sign_in" else "Register an administrator"
        ttk.Label(self.form, text=title, style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))

        if mode == "guest":
            if self.app.table_number is None:
                ttk.Label(self.form, text="Ask an administrator to assign a table to this device.",
                          style="Muted.TLabel", wraplength=340).grid(row=1, column=0, columnspan=2, sticky="w")
                self.admin_tab.focus_set()
                self.fit_window()
                return
            first = self.add_field(1, "name", "Your name")
            button_row, button_text = 2, "Open menu"
        else:
            first = self.add_field(1, "username", "Username")
            first.insert(0, username)
            password = self.add_field(2, "password", "Password", password=True)
            if username:
                first = password
            if mode == "register":
                self.add_field(3, "confirm", "Confirm password", password=True)
                self.add_field(4, "setup", f"MySQL password ({self.app.setup_user})", password=True)
                button_row, button_text = 5, "Register administrator"
            else:
                button_row, button_text = 3, "Sign in"

        ttk.Button(self.form, text=button_text, style="Login.Accent.TButton", command=self.app.action(self.submit)).grid(
            row=button_row, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        if mode != "guest":
            target = "register" if mode == "sign_in" else "sign_in"
            label = "Register an administrator" if mode == "sign_in" else "Back to sign-in"
            ttk.Button(self.form, text=label, command=lambda: self.show(target)).grid(
                row=button_row + 1, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        if mode == "sign_in":
            ttk.Button(self.form, text="Database connection", command=self.app.action(self.configure_database)).grid(
                row=button_row + 2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        if notice:
            ttk.Label(self.form, text=notice, style="Muted.TLabel", wraplength=340).grid(
                row=button_row + 3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        first.focus_set()
        self.fit_window()

    def fit_window(self):
        self.update_idletasks()
        self.winfo_toplevel().minsize(min(self.winfo_reqwidth(), self.winfo_screenwidth() - 32),
                                     min(self.winfo_reqheight(), self.winfo_screenheight() - 72))

    def configure_database(self):
        self.clear_passwords()
        self.app.configure_database()

    def submit(self, event=None):
        if self.mode == "guest":
            if self.app.table_number is None:
                return
            name = self.fields["name"].get().strip()
            if not 1 <= len(name) <= 80:
                raise ValueError("Enter your name, up to 80 characters.")
            self.app.enter_guest(name)
            return

        username = self.fields["username"].get().strip()
        password = self.fields["password"].get()
        if self.mode == "register":
            confirmation = self.fields["confirm"].get()
            setup_password = self.fields["setup"].get()
        self.clear_passwords()
        self.fields["password"].focus_set()
        if not username or not password:
            raise ValueError("Enter an administrator username and password.")
        if len(username) > 64:
            raise ValueError("Enter a username of up to 64 characters.")
        if self.mode == "sign_in":
            self.app.admin_sign_in(username, password)
            return
        if password != confirmation:
            raise ValueError("The passwords must match. Enter them again.")
        if len(password) < 8:
            raise ValueError("Use at least 8 characters for the administrator password.")
        if not setup_password:
            raise ValueError(f"Enter the MySQL password for {self.app.setup_user} to authorize registration.")
        self.app.admin_register(username, password, setup_password)
        self.show("sign_in", username=username, notice="Account created. Sign in with your new password.")
