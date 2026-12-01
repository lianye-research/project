from tkinter import font, ttk


PAPER = "#F4F1E9"
PANEL = "#FFFDF8"
INK = "#183B32"
MUTED = "#52655A"
ACCENT = "#A43C29"
EDGE = "#DDD9CA"


def apply_style(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    families = set(font.families(root))
    sans = next((name for name in ("Inter", "DM Sans", "Roboto", "Segoe UI") if name in families),
                font.nametofont("TkDefaultFont").actual("family"))
    serif = next((name for name in ("Spectral", "STIX Two Text", "Georgia") if name in families), sans)
    root.configure(bg=PAPER)
    style.configure(".", font=(sans, 10), foreground=INK, background=PAPER)
    style.configure("TFrame", background=PAPER)
    style.configure("Panel.TFrame", background=PANEL)
    style.configure("TLabel", background=PAPER)
    style.configure("Panel.TLabel", background=PANEL)
    style.configure("Muted.TLabel", background=PANEL, foreground=MUTED)
    style.configure("Section.TLabel", background=PANEL, foreground=INK, font=(serif, 17, "bold"))
    style.configure("Total.TLabel", background=PANEL, foreground=INK, font=(sans, 13, "bold"))
    style.configure("TEntry", fieldbackground="white", bordercolor=EDGE, padding=(6, 4))
    style.configure("TCombobox", fieldbackground="white", bordercolor=EDGE, padding=(5, 3))
    style.map("TCombobox", fieldbackground=[("readonly", "white")])
    style.configure("TButton", font=(sans, 10), background="#EDEBE1", foreground=INK,
                    padding=(9, 5), borderwidth=0, focusthickness=1, focuscolor=INK)
    style.map("TButton", background=[("active", "#DEDCCD"), ("pressed", "#D1D5C9")])
    style.configure("Accent.TButton", background=INK, foreground="white", font=(sans, 10, "bold"),
                    focuscolor="#DAE7D8")
    style.map("Accent.TButton", background=[("disabled", "#CAD0C6"), ("active", "#265746")],
              foreground=[("disabled", "#424F46"), ("!disabled", "white")])
    style.configure("Danger.TButton", background="#F8EAE4", foreground="#913324")
    style.map("Danger.TButton", background=[("active", "#F1D5CC")])
    style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=INK,
                    borderwidth=0, rowheight=31, font=(sans, 10))
    style.configure("Treeview.Heading", background="#EAECE1", foreground="#294636",
                    padding=(6, 6), font=(sans, 9, "bold"), relief="flat", borderwidth=0)
    style.map("Treeview", background=[("selected", "#CAE1D4")], foreground=[("selected", INK)])
    style.configure("Delivery.Horizontal.TProgressbar", background="#B65538",
                    troughcolor="#E9E8DD", borderwidth=0, thickness=8)
    return sans, serif


def make_table(parent, columns, widths, height=7):
    frame = ttk.Frame(parent, style="Panel.TFrame")
    frame.columnconfigure(0, weight=1)
    frame.rowconfigure(0, weight=1)
    tree = ttk.Treeview(frame, columns=columns, show="headings", selectmode="browse", height=height)
    for column, width in zip(columns, widths):
        tree.heading(column, text=column, anchor="w")
        tree.column(column, width=width, minwidth=32, anchor="w")
    scrollbar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=scrollbar.set)
    tree.grid(row=0, column=0, sticky="nsew")
    scrollbar.grid(row=0, column=1, sticky="ns")
    tree.tag_configure("stripe", background="#F3F4EC")
    return frame, tree
