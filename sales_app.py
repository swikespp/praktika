

from __future__ import annotations

import math
import os
import shutil
import sqlite3
import uuid
from datetime import date, datetime
from tkinter import filedialog

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk

# --------------------------------------------------------------------------
# Пути
# --------------------------------------------------------------------------

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(APP_DIR, "data")
PHOTOS_DIR = os.path.join(DATA_DIR, "photos")
DB_PATH = os.path.join(DATA_DIR, "sales.db")
ICON_PATH = os.path.join(APP_DIR, "assets", "icon.ico")

# --------------------------------------------------------------------------
# Палитра и шрифт
# --------------------------------------------------------------------------

BG = "#0A0A0B"          # основной чёрный фон
CARD = "#141416"        # карточки
CARD_2 = "#1C1C20"      # вторичная поверхность
FIELD = "#19191C"       # поля ввода
BORDER = "#2B2B31"      # границы
BORDER_SOFT = "#222226" # мягкие границы
TEXT = "#F4F4F5"        # основной текст
MUTED = "#92929A"       # вторичный текст
MUTED_2 = "#606068"     # тихий текст
WHITE = "#FFFFFF"
BLACK = "#0A0A0B"

WHITE_HOVER = "#D9D9DC"
DARK_HOVER = "#242428"

FONT = "Segoe UI"

MONTHS = [
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]
MONTHS_LOWER = [m.lower() for m in MONTHS]

PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


# --------------------------------------------------------------------------
# Вспомогательные функции
# --------------------------------------------------------------------------

def fmt_money(value) -> str:

    try:
        value = float(value)
    except (TypeError, ValueError):
        value = 0.0
    value = round(value, 2)
    if abs(value - round(value)) < 0.005:
        body = f"{int(round(value)):,}".replace(",", " ")
    else:
        body = f"{value:,.2f}".replace(",", " ").replace(".", ",")
    return f"{body} ₽"


def fmt_date(iso_date: str | None) -> str:
    if not iso_date:
        return ""
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").strftime("%d.%m.%Y")
    except ValueError:
        return iso_date


def parse_price(raw: str | None) -> float | None:
    """Разбирает цену из строки. Возвращает None, если это не число."""
    if raw is None:
        return None
    cleaned = (
        raw.strip().lower()
        .replace("₽", "")
        .replace("руб.", "")
        .replace("руб", "")
        .replace("\u00a0", "")
        .replace("\u202f", "")
        .replace(" ", "")
        .replace(",", ".")
    )
    if not cleaned:
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


def parse_quantity(raw: str | None) -> int | None:
    """Разбирает количество штук. Возвращает None, если это не целое число."""
    if raw is None:
        return None
    cleaned = (
        raw.strip().lower()
        .replace("шт.", "")
        .replace("шт", "")
        .replace("\u00a0", "")
        .replace(" ", "")
    )
    if not cleaned.isdigit():
        return None
    value = int(cleaned)
    if value < 1 or value > 99999:
        return None
    return value


def margin_summary(purchase_raw: str, sale_raw: str) -> str:
    purchase = parse_price(purchase_raw)
    sale = parse_price(sale_raw)
    if purchase is None or sale is None:
        return "Маржа: —"
    net = sale - purchase
    percent = f" · {net / purchase * 100:+.0f}%" if purchase > 0 else ""
    note = " · ниже закупки" if net < 0 else ""
    return f"Маржа: {fmt_money(net)}{percent}{note}"


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def _rgb(hex_color: str) -> tuple[int, int, int]:
    hex_color = hex_color.lstrip("#")
    return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))


def placeholder_image(size: tuple[int, int], radius: int = 16, bg: str = CARD_2) -> Image.Image:
    """Тёмная плитка с минималистичной вешалкой — заглушка вместо фото."""
    width, height = size
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (0, 0, width - 1, height - 1), radius=radius, fill=_rgb(bg) + (255,)
    )

    side = min(width, height)
    color = _rgb(MUTED_2) + (150,)
    line_width = max(2, int(side * 0.028))
    cx = width / 2
    cy = height / 2 + side * 0.06

    hook_radius = side * 0.09
    hook_cy = cy - side * 0.34
    draw.ellipse(
        (cx - hook_radius, hook_cy - hook_radius,
         cx + hook_radius, hook_cy + hook_radius),
        outline=color, width=line_width,
    )
    draw.line(
        (cx, hook_cy + hook_radius, cx, cy - side * 0.18),
        fill=color, width=line_width,
    )

    top = (cx, cy - side * 0.18)
    left = (cx - side * 0.34, cy + side * 0.18)
    right = (cx + side * 0.34, cy + side * 0.18)
    draw.line((left, top, right, left), fill=color, width=line_width, joint="curve")
    return image


def rounded_photo(source_path: str | None, size: tuple[int, int],
                  radius: int = 16, bg: str = CARD) -> Image.Image:
    """Загружает фото, обрезает под размер и скругляет углы."""
    if not source_path or not os.path.exists(source_path):
        return placeholder_image(size, radius)
    try:
        source = Image.open(source_path)
        source = ImageOps.exif_transpose(source)
        if source.mode in ("RGBA", "LA", "P"):
            source = source.convert("RGBA")
            base = Image.new("RGBA", source.size, _rgb(bg) + (255,))
            base.alpha_composite(source)
            source = base
        source = source.convert("RGB")
        source = ImageOps.fit(source, size, method=Image.Resampling.LANCZOS)
    except (OSError, ValueError):
        return placeholder_image(size, radius)

    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255
    )
    result = Image.new("RGBA", size, (0, 0, 0, 0))
    result.paste(source, (0, 0), mask)
    return result


def ctk_photo(image: Image.Image, size: tuple[int, int]) -> ctk.CTkImage:
    return ctk.CTkImage(light_image=image, dark_image=image, size=size)


def enable_dark_titlebar(window) -> None:
    """Тёмный заголовок окна в Windows 10/11."""
    try:
        import ctypes

        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        for attribute in (20, 19):
            value = ctypes.c_int(1)
            result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)
            )
            if result == 0:
                break
    except Exception:
        pass


def apply_icon(window) -> None:
    if os.path.exists(ICON_PATH):
        try:
            window.iconbitmap(ICON_PATH)
            return
        except Exception:
            pass

    try:
        icon = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(icon)
        draw.rounded_rectangle((1, 1, 62, 62), radius=18, fill=(255, 255, 255, 255))
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 40)
        except OSError:
            font = ImageFont.load_default()
        draw.text((31, 33), "S", font=font, fill=(10, 10, 11, 255), anchor="mm")
        photo = ImageTk.PhotoImage(icon)
        window.iconphoto(True, photo)
        window._icon_ref = photo  # защита от сборки мусора
    except Exception:
        pass


def copy_photo(source_path: str) -> str:
    """Копирует выбранное фото в папку данных и возвращает имя файла."""
    extension = os.path.splitext(source_path)[1].lower()
    if extension not in PHOTO_EXTENSIONS:
        extension = ".png"
    name = f"{uuid.uuid4().hex}{extension}"
    os.makedirs(PHOTOS_DIR, exist_ok=True)
    shutil.copy2(source_path, os.path.join(PHOTOS_DIR, name))
    return name


def remove_photo_file(name: str | None) -> None:
    if not name:
        return
    path = os.path.join(PHOTOS_DIR, os.path.basename(name))
    try:
        os.remove(path)
    except OSError:
        pass


# --------------------------------------------------------------------------
# База данных
# --------------------------------------------------------------------------

class Database:
    def __init__(self, db_path: str, photos_dir: str):
        self.photos_dir = photos_dir
        directory = os.path.dirname(db_path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        os.makedirs(photos_dir, exist_ok=True)
        self.connection = sqlite3.connect(db_path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                photo TEXT,
                description TEXT NOT NULL,
                purchase_price REAL NOT NULL,
                sale_price REAL NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 1,
                sold INTEGER NOT NULL DEFAULT 0,
                sold_date TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                item_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                unit_sale_price REAL NOT NULL,
                unit_purchase_price REAL NOT NULL,
                sold_date TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        self._migrate()
        self.connection.commit()

    def _migrate(self) -> None:
        """Досоздаёт колонку количества и переносит старые отметки «продано»."""
        columns = {
            row[1] for row in self.connection.execute("PRAGMA table_info(items)")
        }
        if "quantity" not in columns:
            self.connection.execute(
                "ALTER TABLE items ADD COLUMN quantity INTEGER NOT NULL DEFAULT 1"
            )

        legacy_items = self.connection.execute(
            "SELECT * FROM items WHERE sold = 1"
        ).fetchall()
        for item in legacy_items:
            exists = self.connection.execute(
                "SELECT 1 FROM sales WHERE item_id = ? LIMIT 1", (item["id"],)
            ).fetchone()
            if not exists:
                sold_date = item["sold_date"] or (item["created_at"] or "")[:10]
                if not sold_date:
                    sold_date = date.today().isoformat()
                self.connection.execute(
                    """
                    INSERT INTO sales (item_id, quantity, unit_sale_price,
                                       unit_purchase_price, sold_date, created_at)
                    VALUES (?, 1, ?, ?, ?, ?)
                    """,
                    (
                        item["id"], item["sale_price"], item["purchase_price"],
                        sold_date,
                        item["created_at"]
                        or datetime.now().isoformat(timespec="seconds"),
                    ),
                )
            # Старый флаг больше не нужен: история хранится в sales.
            # Иначе возвращённая продажа восстановилась бы при следующем запуске.
            self.connection.execute(
                "UPDATE items SET sold = 0, sold_date = NULL WHERE id = ?",
                (item["id"],),
            )

    def add_item(self, photo: str | None, description: str,
                 purchase_price: float, sale_price: float,
                 quantity: int = 1) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO items (photo, description, purchase_price, sale_price,
                               quantity, sold, created_at)
            VALUES (?, ?, ?, ?, ?, 0, ?)
            """,
            (photo, description, purchase_price, sale_price, int(quantity),
             datetime.now().isoformat(timespec="seconds")),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def update_item(self, item_id: int, photo: str | None, description: str,
                    purchase_price: float, sale_price: float,
                    quantity: int) -> None:
        sold = self.sold_quantity(item_id)
        if quantity < sold:
            raise ValueError(f"Нельзя указать меньше проданного: {sold} шт.")
        self.connection.execute(
            """
            UPDATE items
               SET photo = ?, description = ?, purchase_price = ?,
                   sale_price = ?, quantity = ?
             WHERE id = ?
            """,
            (photo, description, purchase_price, sale_price, int(quantity),
             item_id),
        )
        self.connection.commit()

    def delete_item(self, item_id: int) -> str | None:
        row = self.connection.execute(
            "SELECT photo FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        self.connection.execute("DELETE FROM sales WHERE item_id = ?", (item_id,))
        self.connection.execute("DELETE FROM items WHERE id = ?", (item_id,))
        self.connection.commit()
        return row["photo"] if row else None

    def sold_quantity(self, item_id: int) -> int:
        row = self.connection.execute(
            "SELECT COALESCE(SUM(quantity), 0) AS qty FROM sales WHERE item_id = ?",
            (item_id,),
        ).fetchone()
        return int(row["qty"])

    def add_sale(self, item_id: int, quantity: int,
                 sold_date: str | None = None) -> int:
        if quantity < 1:
            raise ValueError("Количество должно быть больше нуля")
        item = self.connection.execute(
            "SELECT * FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        if item is None:
            raise ValueError("Вещь не найдена")
        available = int(item["quantity"]) - self.sold_quantity(item_id)
        if quantity > available:
            raise ValueError(f"В наличии только {available} шт.")
        sale_date = sold_date or date.today().isoformat()
        cursor = self.connection.execute(
            """
            INSERT INTO sales (item_id, quantity, unit_sale_price,
                               unit_purchase_price, sold_date, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                item_id, int(quantity), item["sale_price"],
                item["purchase_price"], sale_date,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def last_sale(self, item_id: int) -> sqlite3.Row | None:
        return self.connection.execute(
            """
            SELECT * FROM sales
             WHERE item_id = ?
             ORDER BY sold_date DESC, id DESC
             LIMIT 1
            """,
            (item_id,),
        ).fetchone()

    def delete_sale(self, sale_id: int) -> None:
        self.connection.execute("DELETE FROM sales WHERE id = ?", (sale_id,))
        self.connection.commit()

    def items(self, status: str = "all") -> list[sqlite3.Row]:
        having = {
            "all": "",
            "stock": " HAVING available_quantity > 0",
            "sold": " HAVING sold_quantity > 0",
        }.get(status, "")
        query = f"""
            SELECT i.*,
                   COALESCE(SUM(s.quantity), 0) AS sold_quantity,
                   i.quantity - COALESCE(SUM(s.quantity), 0) AS available_quantity
              FROM items i
              LEFT JOIN sales s ON s.item_id = i.id
             GROUP BY i.id
            {having}
             ORDER BY (available_quantity > 0) DESC, i.id DESC
        """
        return self.connection.execute(query).fetchall()

    def monthly_stats(self, year: int, month: int) -> dict:
        start = date(year, month, 1)
        end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        row = self.connection.execute(
            """
            SELECT COALESCE(SUM(quantity), 0) AS count,
                   COALESCE(SUM(quantity * unit_sale_price), 0) AS gross,
                   COALESCE(SUM(quantity * (unit_sale_price - unit_purchase_price)), 0) AS net
              FROM sales
             WHERE sold_date >= ? AND sold_date < ?
            """,
            (start.isoformat(), end.isoformat()),
        ).fetchone()
        return {"count": row["count"], "gross": row["gross"], "net": row["net"]}

    def inventory_stats(self) -> dict:
        row = self.connection.execute(
            """
            SELECT COALESCE(SUM(available), 0) AS count,
                   COALESCE(SUM(available * purchase_price), 0) AS cost
              FROM (
                    SELECT i.purchase_price,
                           i.quantity - COALESCE(SUM(s.quantity), 0) AS available
                      FROM items i
                      LEFT JOIN sales s ON s.item_id = i.id
                     GROUP BY i.id
              )
             WHERE available > 0
            """
        ).fetchone()
        return {"count": row["count"], "cost": row["cost"]}

    def reset_all(self) -> None:
        self.connection.execute("DELETE FROM sales")
        self.connection.execute("DELETE FROM items")
        try:
            self.connection.execute(
                "DELETE FROM sqlite_sequence WHERE name IN ('items', 'sales')"
            )
        except sqlite3.Error:
            pass
        self.connection.commit()
        try:
            self.connection.execute("VACUUM")
        except sqlite3.Error:
            pass

    def close(self) -> None:
        try:
            self.connection.close()
        except sqlite3.Error:
            pass


# --------------------------------------------------------------------------
# Диалог подтверждения
# --------------------------------------------------------------------------

class ConfirmDialog(ctk.CTkToplevel):
    def __init__(self, master, title: str, message: str,
                 confirm_text: str = "Удалить"):
        super().__init__(master)
        self.result = False
        self.title(title)
        self.configure(fg_color=BG)
        self.resizable(False, False)
        self.transient(master)

        width, height = 430, 207
        self._center(master, width, height)

        card = ctk.CTkFrame(
            self, fg_color=CARD, corner_radius=22,
            border_width=1, border_color=BORDER_SOFT,
        )
        card.pack(fill="both", expand=True, padx=14, pady=14)

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=22, pady=20)

        ctk.CTkLabel(
            body, text=title, anchor="w",
            font=ctk.CTkFont(family=FONT, size=18, weight="bold"),
            text_color=TEXT,
        ).pack(fill="x")

        ctk.CTkLabel(
            body, text=message, anchor="w", justify="left", wraplength=330,
            font=ctk.CTkFont(family=FONT, size=12),
            text_color=MUTED,
        ).pack(fill="x", pady=(8, 18))

        buttons = ctk.CTkFrame(body, fg_color="transparent")
        buttons.pack(fill="x", side="bottom")
        buttons.grid_columnconfigure(0, weight=1)
        buttons.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(
            buttons, text="Отмена", height=40, corner_radius=12,
            fg_color="transparent", border_width=1, border_color=BORDER,
            hover_color=DARK_HOVER, text_color=TEXT,
            font=ctk.CTkFont(family=FONT, size=12),
            command=self._cancel,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 5))

        ctk.CTkButton(
            buttons, text=confirm_text, height=40, corner_radius=12,
            fg_color=WHITE, hover_color=WHITE_HOVER, text_color=BLACK,
            font=ctk.CTkFont(family=FONT, size=12, weight="bold"),
            command=self._confirm,
        ).grid(row=0, column=1, sticky="ew", padx=(5, 0))

        self.bind("<Escape>", lambda event: self._cancel())
        self.bind("<Return>", lambda event: self._confirm())
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.after(80, self._activate)

    def _center(self, master, width: int, height: int) -> None:
        self.update_idletasks()
        x = master.winfo_rootx() + max(0, (master.winfo_width() - width) // 2)
        y = master.winfo_rooty() + max(0, (master.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _activate(self) -> None:
        try:
            self.grab_set()
            self.focus_force()
        except Exception:
            pass
        enable_dark_titlebar(self)
        apply_icon(self)

    def _confirm(self) -> None:
        self.result = True
        self.destroy()

    def _cancel(self) -> None:
        self.result = False
        self.destroy()


# --------------------------------------------------------------------------
# Диалог редактирования вещи
# --------------------------------------------------------------------------

class EditDialog(ctk.CTkToplevel):
    def __init__(self, master, item: sqlite3.Row, database: Database, on_saved):
        super().__init__(master)
        self.database = database
        self.item = item
        self.on_saved = on_saved

        self.photo_name = item["photo"]
        self.new_photo_source: str | None = None
        self.remove_photo = False
        self._preview_image = None

        self.title("Изменить вещь")
        self.configure(fg_color=BG)
        self.resizable(False, False)
        self.transient(master)

        width, height = 460, 692
        self._center(master, width, height)

        card = ctk.CTkFrame(
            self, fg_color=CARD, corner_radius=22,
            border_width=1, border_color=BORDER_SOFT,
        )
        card.pack(fill="both", expand=True, padx=14, pady=14)

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=22, pady=20)

        ctk.CTkLabel(
            body, text="Изменить вещь", anchor="w",
            font=ctk.CTkFont(family=FONT, size=20, weight="bold"),
            text_color=TEXT,
        ).pack(fill="x")

        ctk.CTkLabel(
            body, text="Обновите фото, описание, цены или количество",
            anchor="w", font=ctk.CTkFont(family=FONT, size=11),
            text_color=MUTED,
        ).pack(fill="x", pady=(2, 14))

        self.preview_size = (384, 176)
        self.preview_label = ctk.CTkLabel(
            body, text="", width=self.preview_size[0], height=self.preview_size[1],
        )
        self.preview_label.pack()

        buttons_row = ctk.CTkFrame(body, fg_color="transparent")
        buttons_row.pack(fill="x", pady=(10, 14))
        buttons_row.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            buttons_row, text="Заменить фото", height=34, corner_radius=11,
            fg_color="transparent", border_width=1, border_color=BORDER,
            hover_color=DARK_HOVER, text_color=TEXT,
            font=ctk.CTkFont(family=FONT, size=11),
            command=self._choose_photo,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self.clear_photo_button = ctk.CTkButton(
            buttons_row, text="Убрать", width=84, height=34, corner_radius=11,
            fg_color="transparent", hover_color=DARK_HOVER,
            text_color=MUTED, text_color_disabled=MUTED_2,
            font=ctk.CTkFont(family=FONT, size=11),
            command=self._clear_photo,
        )
        self.clear_photo_button.grid(row=0, column=1, sticky="e", padx=(5, 0))

        field_font = ctk.CTkFont(family=FONT, size=10, weight="bold")
        entry_font = ctk.CTkFont(family=FONT, size=13)

        ctk.CTkLabel(
            body, text="ОПИСАНИЕ", anchor="w", font=field_font, text_color=MUTED,
        ).pack(fill="x")
        self.description_entry = ctk.CTkEntry(
            body, height=42, corner_radius=12, fg_color=FIELD, border_color=BORDER,
            border_width=1, text_color=TEXT, placeholder_text_color=MUTED_2,
            placeholder_text="Например: Худи Balenciaga, размер M",
            font=entry_font,
        )
        self.description_entry.pack(fill="x", pady=(6, 12))
        self.description_entry.insert(0, item["description"])

        prices_row = ctk.CTkFrame(body, fg_color="transparent")
        prices_row.pack(fill="x")
        prices_row.grid_columnconfigure(0, weight=1)
        prices_row.grid_columnconfigure(1, weight=1)
        prices_row.grid_columnconfigure(2, minsize=84)

        purchase_box = ctk.CTkFrame(prices_row, fg_color="transparent")
        purchase_box.grid(row=0, column=0, sticky="ew", padx=(0, 5))
        ctk.CTkLabel(
            purchase_box, text="ЦЕНА ЗАКУПКИ, ₽", anchor="w",
            font=field_font, text_color=MUTED,
        ).pack(fill="x")
        self.purchase_entry = ctk.CTkEntry(
            purchase_box, height=42, corner_radius=12, fg_color=FIELD,
            border_color=BORDER, border_width=1, text_color=TEXT,
            placeholder_text="0", placeholder_text_color=MUTED_2,
            font=entry_font,
        )
        self.purchase_entry.pack(fill="x", pady=(6, 0))
        self.purchase_entry.insert(0, self._format_price_value(item["purchase_price"]))

        sale_box = ctk.CTkFrame(prices_row, fg_color="transparent")
        sale_box.grid(row=0, column=1, sticky="ew", padx=(5, 0))
        ctk.CTkLabel(
            sale_box, text="ЦЕНА ПРОДАЖИ, ₽", anchor="w",
            font=field_font, text_color=MUTED,
        ).pack(fill="x")
        self.sale_entry = ctk.CTkEntry(
            sale_box, height=42, corner_radius=12, fg_color=FIELD,
            border_color=BORDER, border_width=1, text_color=TEXT,
            placeholder_text="0", placeholder_text_color=MUTED_2,
            font=entry_font,
        )
        self.sale_entry.pack(fill="x", pady=(6, 0))
        self.sale_entry.insert(0, self._format_price_value(item["sale_price"]))

        quantity_box = ctk.CTkFrame(prices_row, fg_color="transparent")
        quantity_box.grid(row=0, column=2, sticky="ew", padx=(5, 0))
        ctk.CTkLabel(
            quantity_box, text="КОЛ-ВО, ШТ", anchor="w",
            font=field_font, text_color=MUTED,
        ).pack(fill="x")
        self.quantity_entry = ctk.CTkEntry(
            quantity_box, height=42, corner_radius=12, fg_color=FIELD,
            border_color=BORDER, border_width=1, text_color=TEXT,
            font=entry_font,
        )
        self.quantity_entry.pack(fill="x", pady=(6, 0))
        self.quantity_entry.insert(0, str(item["quantity"]))

        sold = int(item["sold_quantity"]) if "sold_quantity" in item.keys() else 0
        available = int(item["available_quantity"]) if "available_quantity" in item.keys() else int(item["quantity"]) - sold
        self.stock_label = ctk.CTkLabel(
            body,
            text=f"Продано {sold} шт. · в наличии {max(0, available)} шт.",
            anchor="w", font=ctk.CTkFont(family=FONT, size=10),
            text_color=MUTED_2,
        )
        self.stock_label.pack(fill="x", pady=(8, 0))

        self.margin_label = ctk.CTkLabel(
            body, text="Маржа: —", anchor="w",
            font=ctk.CTkFont(family=FONT, size=12, weight="bold"),
            text_color=MUTED,
        )
        self.margin_label.pack(fill="x", pady=(8, 6))

        self.error_label = ctk.CTkLabel(
            body, text="", anchor="w",
            font=ctk.CTkFont(family=FONT, size=11),
            text_color=WHITE,
        )
        self.error_label.pack(fill="x", pady=(0, 6))

        actions = ctk.CTkFrame(body, fg_color="transparent")
        actions.pack(fill="x", side="bottom")
        actions.grid_columnconfigure(0, weight=1)
        actions.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(
            actions, text="Отмена", height=42, corner_radius=12,
            fg_color="transparent", border_width=1, border_color=BORDER,
            hover_color=DARK_HOVER, text_color=TEXT,
            font=ctk.CTkFont(family=FONT, size=12),
            command=self.destroy,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 5))

        ctk.CTkButton(
            actions, text="Сохранить", height=42, corner_radius=12,
            fg_color=WHITE, hover_color=WHITE_HOVER, text_color=BLACK,
            font=ctk.CTkFont(family=FONT, size=12, weight="bold"),
            command=self._save,
        ).grid(row=0, column=1, sticky="ew", padx=(5, 0))

        self.purchase_entry.bind("<KeyRelease>", self._update_margin)
        self.sale_entry.bind("<KeyRelease>", self._update_margin)
        self.quantity_entry.bind("<KeyRelease>", self._update_stock_preview)
        self.description_entry.bind("<Return>", lambda event: self._save())
        self.purchase_entry.bind("<Return>", lambda event: self._save())
        self.sale_entry.bind("<Return>", lambda event: self._save())
        self.quantity_entry.bind("<Return>", lambda event: self._save())
        self.bind("<Escape>", lambda event: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        self._refresh_preview()
        self._update_margin()
        self.after(80, self._activate)

    @staticmethod
    def _format_price_value(value: float) -> str:
        value = float(value)
        if abs(value - round(value)) < 0.005:
            return str(int(round(value)))
        return f"{value:.2f}".replace(".", ",")

    def _center(self, master, width: int, height: int) -> None:
        self.update_idletasks()
        x = master.winfo_rootx() + max(0, (master.winfo_width() - width) // 2)
        y = master.winfo_rooty() + max(0, (master.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _activate(self) -> None:
        try:
            self.grab_set()
            self.description_entry.focus_set()
        except Exception:
            pass
        enable_dark_titlebar(self)
        apply_icon(self)

    def _choose_photo(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="Выберите фото вещи",
            filetypes=[
                ("Изображения", "*.jpg *.jpeg *.png *.webp *.bmp"),
                ("Все файлы", "*.*"),
            ],
        )
        if not path:
            return
        self.new_photo_source = path
        self.remove_photo = False
        self._refresh_preview()

    def _clear_photo(self) -> None:
        self.new_photo_source = None
        self.remove_photo = True
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        if self.new_photo_source:
            source = self.new_photo_source
        elif self.photo_name and not self.remove_photo:
            source = os.path.join(PHOTOS_DIR, self.photo_name)
        else:
            source = None

        image = rounded_photo(source, self.preview_size, radius=16)
        self._preview_image = ctk_photo(image, self.preview_size)
        self.preview_label.configure(image=self._preview_image)

        has_photo = bool(source)
        self.clear_photo_button.configure(state="normal" if has_photo else "disabled")

    def _update_margin(self, event=None) -> None:
        self.margin_label.configure(
            text=margin_summary(
                self.purchase_entry.get(), self.sale_entry.get()
            )
        )

    def _update_stock_preview(self, event=None) -> None:
        sold = int(self.item["sold_quantity"]) if "sold_quantity" in self.item.keys() else 0
        quantity = parse_quantity(self.quantity_entry.get())
        if quantity is None:
            text = f"Продано {sold} шт."
        else:
            text = (
                f"Продано {sold} шт. · "
                f"в наличии {max(0, quantity - sold)} шт."
            )
        self.stock_label.configure(text=text)

    def _save(self) -> None:
        description = self.description_entry.get().strip()
        purchase = parse_price(self.purchase_entry.get())
        sale = parse_price(self.sale_entry.get())
        quantity = parse_quantity(self.quantity_entry.get())
        sold = int(self.item["sold_quantity"]) if "sold_quantity" in self.item.keys() else 0

        if not description:
            self.error_label.configure(text="Введите описание вещи")
            self.description_entry.focus_set()
            return
        if purchase is None:
            self.error_label.configure(text="Укажите цену закупки числом")
            self.purchase_entry.focus_set()
            return
        if sale is None:
            self.error_label.configure(text="Укажите цену продажи числом")
            self.sale_entry.focus_set()
            return
        if quantity is None:
            self.error_label.configure(text="Укажите количество целым числом")
            self.quantity_entry.focus_set()
            return
        if quantity < sold:
            self.error_label.configure(
                text=f"Уже продано {sold} шт. — количество не может быть меньше"
            )
            self.quantity_entry.focus_set()
            return

        old_photo = self.item["photo"]
        new_photo = old_photo
        stored_photo = None
        try:
            if self.new_photo_source:
                stored_photo = copy_photo(self.new_photo_source)
                new_photo = stored_photo
            elif self.remove_photo:
                new_photo = None
        except OSError:
            self.error_label.configure(text="Не удалось сохранить фотографию")
            return

        try:
            self.database.update_item(
                self.item["id"], new_photo, description, purchase, sale, quantity
            )
        except ValueError as error:
            if stored_photo:
                remove_photo_file(stored_photo)
            self.error_label.configure(text=str(error))
            return
        except sqlite3.Error:
            if stored_photo:
                remove_photo_file(stored_photo)
            self.error_label.configure(text="Не удалось сохранить изменения")
            return

        if old_photo and old_photo != new_photo:
            remove_photo_file(old_photo)

        self.on_saved()
        self.destroy()


# --------------------------------------------------------------------------
# Диалог продажи
# --------------------------------------------------------------------------

class SaleDialog(ctk.CTkToplevel):
    def __init__(self, master, item: sqlite3.Row, database: Database, on_sold):
        super().__init__(master)
        self.item = item
        self.database = database
        self.on_sold = on_sold
        self.available = max(0, int(item["available_quantity"]))

        self.title("Продать вещь")
        self.configure(fg_color=BG)
        self.resizable(False, False)
        self.transient(master)

        width, height = 430, 470
        self._center(master, width, height)

        card = ctk.CTkFrame(
            self, fg_color=CARD, corner_radius=22,
            border_width=1, border_color=BORDER_SOFT,
        )
        card.pack(fill="both", expand=True, padx=14, pady=14)

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=22, pady=20)

        ctk.CTkLabel(
            body, text="Продать вещь", anchor="w",
            font=ctk.CTkFont(family=FONT, size=20, weight="bold"),
            text_color=TEXT,
        ).pack(fill="x")

        description = item["description"]
        if len(description) > 74:
            description = description[:71] + "…"
        ctk.CTkLabel(
            body, text=description, anchor="w", justify="left", wraplength=340,
            font=ctk.CTkFont(family=FONT, size=11),
            text_color=MUTED,
        ).pack(fill="x", pady=(3, 0))

        info = ctk.CTkFrame(body, fg_color=FIELD, corner_radius=14)
        info.pack(fill="x", pady=(14, 16))
        for column in range(3):
            info.grid_columnconfigure(column, weight=1, uniform="sale_info")

        sale_price = float(item["sale_price"])
        purchase_price = float(item["purchase_price"])
        values = (
            ("В НАЛИЧИИ", f"{self.available} шт."),
            ("ЦЕНА", fmt_money(sale_price)),
            ("МАРЖА", fmt_money(sale_price - purchase_price)),
        )
        for column, (title, value) in enumerate(values):
            box = ctk.CTkFrame(info, fg_color="transparent")
            box.grid(row=0, column=column, sticky="nsew", padx=14, pady=12)
            ctk.CTkLabel(
                box, text=title, anchor="w",
                font=ctk.CTkFont(family=FONT, size=8, weight="bold"),
                text_color=MUTED_2,
            ).pack(fill="x")
            ctk.CTkLabel(
                box, text=value, anchor="w",
                font=ctk.CTkFont(family=FONT, size=14, weight="bold"),
                text_color=TEXT,
            ).pack(fill="x", pady=(2, 0))

        ctk.CTkLabel(
            body, text="КОЛИЧЕСТВО, ШТ", anchor="w",
            font=ctk.CTkFont(family=FONT, size=10, weight="bold"),
            text_color=MUTED,
        ).pack(fill="x")

        stepper = ctk.CTkFrame(body, fg_color="transparent")
        stepper.pack(fill="x", pady=(6, 14))
        stepper.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(
            stepper, text="−", width=44, height=44, corner_radius=12,
            fg_color=FIELD, hover_color=DARK_HOVER, text_color=TEXT,
            border_width=1, border_color=BORDER,
            font=ctk.CTkFont(family=FONT, size=18),
            command=lambda: self._step(-1),
        ).grid(row=0, column=0, sticky="w")

        self.quantity_entry = ctk.CTkEntry(
            stepper, height=44, corner_radius=12, fg_color=FIELD,
            border_color=BORDER, border_width=1, text_color=TEXT,
            justify="center", font=ctk.CTkFont(family=FONT, size=16, weight="bold"),
        )
        self.quantity_entry.grid(row=0, column=1, sticky="ew", padx=6)
        self.quantity_entry.insert(0, "1")

        ctk.CTkButton(
            stepper, text="+", width=44, height=44, corner_radius=12,
            fg_color=FIELD, hover_color=DARK_HOVER, text_color=TEXT,
            border_width=1, border_color=BORDER,
            font=ctk.CTkFont(family=FONT, size=17),
            command=lambda: self._step(1),
        ).grid(row=0, column=2, sticky="e")

        self.total_label = ctk.CTkLabel(
            body, text=fmt_money(sale_price), anchor="center",
            font=ctk.CTkFont(family=FONT, size=25, weight="bold"),
            text_color=TEXT,
        )
        self.total_label.pack(fill="x")

        self.total_caption = ctk.CTkLabel(
            body, text="итого за 1 шт.", anchor="center",
            font=ctk.CTkFont(family=FONT, size=10),
            text_color=MUTED_2,
        )
        self.total_caption.pack(fill="x", pady=(1, 0))

        self.error_label = ctk.CTkLabel(
            body, text="", anchor="w",
            font=ctk.CTkFont(family=FONT, size=11),
            text_color=WHITE,
        )
        self.error_label.pack(fill="x", pady=(10, 4))

        actions = ctk.CTkFrame(body, fg_color="transparent")
        actions.pack(fill="x", side="bottom")
        actions.grid_columnconfigure(0, weight=1)
        actions.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(
            actions, text="Отмена", height=42, corner_radius=12,
            fg_color="transparent", border_width=1, border_color=BORDER,
            hover_color=DARK_HOVER, text_color=TEXT,
            font=ctk.CTkFont(family=FONT, size=12),
            command=self.destroy,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 5))

        ctk.CTkButton(
            actions, text="Продать", height=42, corner_radius=12,
            fg_color=WHITE, hover_color=WHITE_HOVER, text_color=BLACK,
            font=ctk.CTkFont(family=FONT, size=12, weight="bold"),
            command=self._sell,
        ).grid(row=0, column=1, sticky="ew", padx=(5, 0))

        self.quantity_entry.bind("<KeyRelease>", self._update_total)
        self.quantity_entry.bind("<Return>", lambda event: self._sell())
        self.bind("<Escape>", lambda event: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.after(80, self._activate)

    def _center(self, master, width: int, height: int) -> None:
        self.update_idletasks()
        x = master.winfo_rootx() + max(0, (master.winfo_width() - width) // 2)
        y = master.winfo_rooty() + max(0, (master.winfo_height() - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _activate(self) -> None:
        try:
            self.grab_set()
            self.quantity_entry.focus_set()
            self.quantity_entry.select_range(0, "end")
        except Exception:
            pass
        enable_dark_titlebar(self)
        apply_icon(self)

    def _current_quantity(self) -> int | None:
        return parse_quantity(self.quantity_entry.get())

    def _step(self, delta: int) -> None:
        quantity = self._current_quantity() or 1
        quantity = max(1, min(self.available, quantity + delta))
        self.quantity_entry.delete(0, "end")
        self.quantity_entry.insert(0, str(quantity))
        self._update_total()

    def _update_total(self, event=None) -> None:
        quantity = self._current_quantity()
        if quantity is None or quantity > self.available:
            self.total_label.configure(text="—")
            self.total_caption.configure(text=f"введите от 1 до {self.available}")
            return
        total = quantity * float(self.item["sale_price"])
        self.total_label.configure(text=fmt_money(total))
        self.total_caption.configure(
            text=f"итого за {quantity} {plural(quantity, 'штуку', 'штуки', 'штук')}"
        )

    def _sell(self) -> None:
        quantity = self._current_quantity()
        if quantity is None:
            self.error_label.configure(text="Укажите количество целым числом")
            self.quantity_entry.focus_set()
            return
        if quantity > self.available:
            self.error_label.configure(
                text=f"В наличии только {self.available} шт."
            )
            self.quantity_entry.focus_set()
            return
        try:
            self.database.add_sale(self.item["id"], quantity)
        except ValueError as error:
            self.error_label.configure(text=str(error))
            return
        except sqlite3.Error:
            self.error_label.configure(text="Не удалось сохранить продажу")
            return

        self.on_sold()
        self.destroy()


# --------------------------------------------------------------------------
# Главное окно
# --------------------------------------------------------------------------

class SalesApp(ctk.CTk):
    def __init__(self):
        ctk.set_appearance_mode("dark")
        super().__init__()

        self.title("SALES — учёт продаж одежды")
        self.configure(fg_color=BG)
        self.minsize(1100, 780)

        width, height = 1260, 840
        x = max(0, (self.winfo_screenwidth() - width) // 2)
        y = max(0, (self.winfo_screenheight() - height) // 2 - 24)
        self.geometry(f"{width}x{height}+{x}+{y}")

        self.database = Database(DB_PATH, PHOTOS_DIR)

        today = date.today()
        self.year = today.year
        self.month = today.month

        self.pending_photo: str | None = None
        self.active_filter = "all"
        self._form_preview = None
        self._thumb_cache: dict[str, ctk.CTkImage] = {}
        self.filter_buttons: dict[str, ctk.CTkButton] = {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()
        self._build_content()
        self._refresh_all()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(80, self._finish_startup)

    # ------------------------------------------------------------------
    # Построение интерфейса
    # ------------------------------------------------------------------

    def _finish_startup(self) -> None:
        enable_dark_titlebar(self)
        apply_icon(self)

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=30, pady=(18, 10))
        header.grid_columnconfigure(1, weight=1)
        self.header = header

        brand = ctk.CTkFrame(header, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            brand, text="S", width=42, height=42, corner_radius=13,
            fg_color=WHITE, text_color=BLACK,
            font=ctk.CTkFont(family=FONT, size=20, weight="bold"),
        ).pack(side="left")

        brand_text = ctk.CTkFrame(brand, fg_color="transparent")
        brand_text.pack(side="left", padx=(12, 0))
        ctk.CTkLabel(
            brand_text, text="SALES", anchor="w",
            font=ctk.CTkFont(family=FONT, size=17, weight="bold"),
            text_color=TEXT,
        ).pack(anchor="w")
        ctk.CTkLabel(
            brand_text, text="учёт продаж брендовой одежды", anchor="w",
            font=ctk.CTkFont(family=FONT, size=11),
            text_color=MUTED,
        ).pack(anchor="w")

        month_box = ctk.CTkFrame(
            header, fg_color=CARD, corner_radius=16,
            border_width=1, border_color=BORDER_SOFT,
        )
        month_box.grid(row=0, column=2, sticky="e")

        ctk.CTkButton(
            month_box, text="←", width=36, height=36, corner_radius=11,
            fg_color="transparent", hover_color=DARK_HOVER, text_color=TEXT,
            font=ctk.CTkFont(family=FONT, size=15),
            command=lambda: self._shift_month(-1),
        ).pack(side="left", padx=(5, 0), pady=5)

        self.month_label = ctk.CTkLabel(
            month_box, text="—", width=138,
            font=ctk.CTkFont(family=FONT, size=13, weight="bold"),
            text_color=TEXT,
        )
        self.month_label.pack(side="left", padx=2)

        ctk.CTkButton(
            month_box, text="→", width=36, height=36, corner_radius=11,
            fg_color="transparent", hover_color=DARK_HOVER, text_color=TEXT,
            font=ctk.CTkFont(family=FONT, size=15),
            command=lambda: self._shift_month(1),
        ).pack(side="left", padx=(0, 5), pady=5)

    def _build_content(self) -> None:
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.grid(row=1, column=0, sticky="nsew", padx=30, pady=(4, 26))
        content.grid_rowconfigure(0, weight=1)
        content.grid_columnconfigure(0, minsize=352)
        content.grid_columnconfigure(1, weight=1)
        self.content = content

        self._build_form(content)

        dashboard = ctk.CTkFrame(content, fg_color="transparent")
        dashboard.grid(row=0, column=1, sticky="nsew")
        dashboard.grid_columnconfigure(0, weight=1)
        dashboard.grid_rowconfigure(2, weight=1)
        self.dashboard = dashboard

        self._build_stats(dashboard)
        self._build_toolbar(dashboard)

        self.list_frame = ctk.CTkScrollableFrame(
            dashboard,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_fg_color=BG,
            scrollbar_button_color=BORDER,
            scrollbar_button_hover_color=MUTED_2,
        )
        self.list_frame.grid(row=2, column=0, sticky="nsew")

    # -------------------------- форма добавления ----------------------

    def _build_form(self, parent) -> None:
        form = ctk.CTkFrame(
            parent, fg_color=CARD, corner_radius=22,
            border_width=1, border_color=BORDER_SOFT,
        )
        form.grid(row=0, column=0, sticky="nsew", padx=(0, 22))
        self.form = form

        footer = ctk.CTkFrame(form, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=22, pady=(0, 12))

        ctk.CTkLabel(
            footer, text="Все данные хранятся локально", anchor="w",
            font=ctk.CTkFont(family=FONT, size=9),
            text_color=MUTED_2,
        ).pack(side="left")

        ctk.CTkButton(
            footer, text="Сбросить всё", width=92, height=26, corner_radius=8,
            fg_color="transparent", hover_color=DARK_HOVER,
            text_color=MUTED, font=ctk.CTkFont(family=FONT, size=10),
            command=self._reset_all,
        ).pack(side="right")

        body = ctk.CTkFrame(form, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=22, pady=(22, 8))

        ctk.CTkLabel(
            body, text="Новая вещь", anchor="w",
            font=ctk.CTkFont(family=FONT, size=20, weight="bold"),
            text_color=TEXT,
        ).pack(fill="x")
        ctk.CTkLabel(
            body, text="Добавьте фото, описание и цены", anchor="w",
            font=ctk.CTkFont(family=FONT, size=11),
            text_color=MUTED,
        ).pack(fill="x", pady=(2, 14))

        self.preview_size = (300, 194)
        self.preview_label = ctk.CTkLabel(
            body, text="", width=self.preview_size[0], height=self.preview_size[1],
        )
        self.preview_label.pack()
        self.preview_label.bind("<Button-1>", lambda event: self._choose_form_photo())

        photo_buttons = ctk.CTkFrame(body, fg_color="transparent")
        photo_buttons.pack(fill="x", pady=(10, 14))
        photo_buttons.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(
            photo_buttons, text="Загрузить фото", height=34, corner_radius=11,
            fg_color="transparent", border_width=1, border_color=BORDER,
            hover_color=DARK_HOVER, text_color=TEXT,
            font=ctk.CTkFont(family=FONT, size=11),
            command=self._choose_form_photo,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self.clear_photo_button = ctk.CTkButton(
            photo_buttons, text="Убрать", width=84, height=34, corner_radius=11,
            fg_color="transparent", hover_color=DARK_HOVER,
            text_color=MUTED, text_color_disabled=MUTED_2,
            font=ctk.CTkFont(family=FONT, size=11), state="disabled",
            command=self._clear_form_photo,
        )
        self.clear_photo_button.grid(row=0, column=1, sticky="e", padx=(5, 0))
        self._set_form_preview(None)

        field_font = ctk.CTkFont(family=FONT, size=10, weight="bold")
        entry_font = ctk.CTkFont(family=FONT, size=13)

        ctk.CTkLabel(
            body, text="ОПИСАНИЕ", anchor="w",
            font=field_font, text_color=MUTED,
        ).pack(fill="x")
        self.description_entry = ctk.CTkEntry(
            body, height=40, corner_radius=12, fg_color=FIELD,
            border_color=BORDER, border_width=1, text_color=TEXT,
            placeholder_text="Например: Куртка Moncler, размер L",
            placeholder_text_color=MUTED_2, font=entry_font,
        )
        self.description_entry.pack(fill="x", pady=(6, 13))

        prices_row = ctk.CTkFrame(body, fg_color="transparent")
        prices_row.pack(fill="x")
        prices_row.grid_columnconfigure(0, weight=1)
        prices_row.grid_columnconfigure(1, weight=1)
        prices_row.grid_columnconfigure(2, minsize=78)

        purchase_box = ctk.CTkFrame(prices_row, fg_color="transparent")
        purchase_box.grid(row=0, column=0, sticky="ew", padx=(0, 5))
        ctk.CTkLabel(
            purchase_box, text="ЗАКУПКА, ₽", anchor="w",
            font=field_font, text_color=MUTED,
        ).pack(fill="x")
        self.purchase_entry = ctk.CTkEntry(
            purchase_box, height=40, corner_radius=12, fg_color=FIELD,
            border_color=BORDER, border_width=1, text_color=TEXT,
            placeholder_text="0", placeholder_text_color=MUTED_2,
            font=entry_font,
        )
        self.purchase_entry.pack(fill="x", pady=(6, 0))

        sale_box = ctk.CTkFrame(prices_row, fg_color="transparent")
        sale_box.grid(row=0, column=1, sticky="ew", padx=(5, 0))
        ctk.CTkLabel(
            sale_box, text="ПРОДАЖА, ₽", anchor="w",
            font=field_font, text_color=MUTED,
        ).pack(fill="x")
        self.sale_entry = ctk.CTkEntry(
            sale_box, height=40, corner_radius=12, fg_color=FIELD,
            border_color=BORDER, border_width=1, text_color=TEXT,
            placeholder_text="0", placeholder_text_color=MUTED_2,
            font=entry_font,
        )
        self.sale_entry.pack(fill="x", pady=(6, 0))

        quantity_box = ctk.CTkFrame(prices_row, fg_color="transparent")
        quantity_box.grid(row=0, column=2, sticky="ew", padx=(5, 0))
        ctk.CTkLabel(
            quantity_box, text="КОЛ-ВО", anchor="w",
            font=field_font, text_color=MUTED,
        ).pack(fill="x")
        self.quantity_entry = ctk.CTkEntry(
            quantity_box, height=40, corner_radius=12, fg_color=FIELD,
            border_color=BORDER, border_width=1, text_color=TEXT,
            justify="center", font=entry_font,
        )
        self.quantity_entry.pack(fill="x", pady=(6, 0))
        self.quantity_entry.insert(0, "1")

        self.margin_label = ctk.CTkLabel(
            body, text="Маржа: —", anchor="w",
            font=ctk.CTkFont(family=FONT, size=12, weight="bold"),
            text_color=MUTED,
        )
        self.margin_label.pack(fill="x", pady=(14, 12))

        ctk.CTkButton(
            body, text="Добавить вещь", height=46, corner_radius=13,
            fg_color=WHITE, hover_color=WHITE_HOVER, text_color=BLACK,
            font=ctk.CTkFont(family=FONT, size=12, weight="bold"),
            command=self._add_item,
        ).pack(fill="x")

        self.form_status = ctk.CTkLabel(
            body, text="", anchor="w", justify="left", wraplength=300,
            font=ctk.CTkFont(family=FONT, size=10),
            text_color=MUTED,
        )
        self.form_status.pack(fill="x", pady=(8, 0))

        self.purchase_entry.bind("<KeyRelease>", self._update_form_margin)
        self.sale_entry.bind("<KeyRelease>", self._update_form_margin)
        self.description_entry.bind("<Return>", lambda event: self._add_item())
        self.purchase_entry.bind("<Return>", lambda event: self._add_item())
        self.sale_entry.bind("<Return>", lambda event: self._add_item())
        self.quantity_entry.bind("<Return>", lambda event: self._add_item())

    # ------------------------------ статистика -------------------------

    def _build_stats(self, parent) -> None:
        stats = ctk.CTkFrame(parent, fg_color="transparent")
        stats.grid(row=0, column=0, sticky="ew")
        for column in range(3):
            stats.grid_columnconfigure(column, weight=1, uniform="stats")

        self.gross_value, self.gross_sub = self._stat_card(
            stats, 0, "ВЫРУЧКА · ГРЯЗНЫМИ", "за месяц"
        )
        self.net_value, self.net_sub = self._stat_card(
            stats, 1, "ПРИБЫЛЬ · ЧИСТЫМИ", "выручка минус закупка"
        )
        self.sold_value, self.sold_sub = self._stat_card(
            stats, 2, "ПРОДАНО", "вещей за месяц"
        )

    def _stat_card(self, parent, column: int, title: str, subtitle: str):
        card = ctk.CTkFrame(
            parent, fg_color=CARD, corner_radius=20,
            border_width=1, border_color=BORDER_SOFT,
        )
        gap = ((0, 6), (6, 6), (6, 0))[column]
        card.grid(row=0, column=column, sticky="nsew", padx=gap)

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=18, pady=15)

        ctk.CTkLabel(
            inner, text=title, anchor="w",
            font=ctk.CTkFont(family=FONT, size=9, weight="bold"),
            text_color=MUTED,
        ).pack(fill="x")

        value = ctk.CTkLabel(
            inner, text="0 ₽", anchor="w",
            font=ctk.CTkFont(family=FONT, size=25, weight="bold"),
            text_color=TEXT,
        )
        value.pack(fill="x", pady=(4, 1))

        subtitle_label = ctk.CTkLabel(
            inner, text=subtitle, anchor="w",
            font=ctk.CTkFont(family=FONT, size=10),
            text_color=MUTED_2,
        )
        subtitle_label.pack(fill="x")

        return value, subtitle_label

    # ------------------------------- панель ----------------------------

    def _build_toolbar(self, parent) -> None:
        toolbar = ctk.CTkFrame(parent, fg_color="transparent")
        toolbar.grid(row=1, column=0, sticky="ew", pady=(16, 10))
        toolbar.grid_columnconfigure(0, weight=1)
        self.toolbar = toolbar

        titles = ctk.CTkFrame(toolbar, fg_color="transparent")
        titles.grid(row=0, column=0, sticky="w")

        ctk.CTkLabel(
            titles, text="Товары", anchor="w",
            font=ctk.CTkFont(family=FONT, size=15, weight="bold"),
            text_color=TEXT,
        ).pack(anchor="w")

        self.inventory_label = ctk.CTkLabel(
            titles, text="", anchor="w",
            font=ctk.CTkFont(family=FONT, size=10),
            text_color=MUTED_2,
        )
        self.inventory_label.pack(anchor="w", pady=(1, 0))

        filter_box = ctk.CTkFrame(toolbar, fg_color=FIELD, corner_radius=13)
        filter_box.grid(row=0, column=1, sticky="e")

        for key, text in (("all", "Все"), ("stock", "В наличии"), ("sold", "Продано")):
            button = ctk.CTkButton(
                filter_box, text=text, width=82, height=30, corner_radius=10,
                font=ctk.CTkFont(family=FONT, size=10, weight="bold"),
                command=lambda value=key: self._set_filter(value),
            )
            button.pack(side="left", padx=3, pady=3)
            self.filter_buttons[key] = button

        self._update_filter_buttons()

    # ------------------------------------------------------------------
    # Логика интерфейса
    # ------------------------------------------------------------------

    def _shift_month(self, delta: int) -> None:
        month_index = self.month - 1 + delta
        year_shift, new_month = divmod(month_index, 12)
        self.year += year_shift
        self.month = new_month + 1
        self._refresh_stats()

    def _set_filter(self, status: str) -> None:
        self.active_filter = status
        self._update_filter_buttons()
        self._refresh_list()

    def _update_filter_buttons(self) -> None:
        for key, button in self.filter_buttons.items():
            if key == self.active_filter:
                button.configure(
                    fg_color=WHITE, hover_color=WHITE_HOVER,
                    text_color=BLACK,
                )
            else:
                button.configure(
                    fg_color="transparent", hover_color=DARK_HOVER,
                    text_color=MUTED,
                )

    def _choose_form_photo(self) -> None:
        path = filedialog.askopenfilename(
            parent=self,
            title="Выберите фото вещи",
            filetypes=[
                ("Изображения", "*.jpg *.jpeg *.png *.webp *.bmp"),
                ("Все файлы", "*.*"),
            ],
        )
        if not path:
            return
        self.pending_photo = path
        self._set_form_preview(path)
        self.form_status.configure(text="")

    def _clear_form_photo(self) -> None:
        self.pending_photo = None
        self._set_form_preview(None)

    def _set_form_preview(self, source: str | None) -> None:
        image = rounded_photo(source, self.preview_size, radius=16)
        self._form_preview = ctk_photo(image, self.preview_size)
        self.preview_label.configure(image=self._form_preview)
        self.clear_photo_button.configure(
            state="normal" if source else "disabled"
        )

    def _update_form_margin(self, event=None) -> None:
        self.margin_label.configure(
            text=margin_summary(
                self.purchase_entry.get(), self.sale_entry.get()
            )
        )

    def _set_form_status(self, text: str, error: bool = False) -> None:
        self.form_status.configure(
            text=text, text_color=WHITE if error else MUTED
        )

    def _add_item(self) -> None:
        description = self.description_entry.get().strip()
        purchase = parse_price(self.purchase_entry.get())
        sale = parse_price(self.sale_entry.get())
        quantity = parse_quantity(self.quantity_entry.get())

        if not description:
            self._set_form_status("Введите описание вещи", error=True)
            self.description_entry.focus_set()
            return
        if purchase is None:
            self._set_form_status("Укажите цену закупки числом", error=True)
            self.purchase_entry.focus_set()
            return
        if sale is None:
            self._set_form_status("Укажите цену продажи числом", error=True)
            self.sale_entry.focus_set()
            return
        if quantity is None:
            self._set_form_status("Укажите количество целым числом", error=True)
            self.quantity_entry.focus_set()
            return

        stored_photo = None
        if self.pending_photo:
            try:
                stored_photo = copy_photo(self.pending_photo)
            except OSError:
                self._set_form_status("Не удалось сохранить фотографию", error=True)
                return

        try:
            self.database.add_item(
                stored_photo, description, purchase, sale, quantity
            )
        except sqlite3.Error:
            if stored_photo:
                remove_photo_file(stored_photo)
            self._set_form_status("Не удалось сохранить запись", error=True)
            return

        for entry in (self.description_entry, self.purchase_entry, self.sale_entry):
            entry.delete(0, "end")
        self.quantity_entry.delete(0, "end")
        self.quantity_entry.insert(0, "1")
        self.pending_photo = None
        self._set_form_preview(None)
        self.margin_label.configure(text="Маржа: —")
        self._set_form_status("Вещь добавлена")

        if self.active_filter != "all":
            self.active_filter = "all"
            self._update_filter_buttons()

        self._refresh_all()
        self.description_entry.focus_set()

    def _open_sale_dialog(self, item: sqlite3.Row) -> None:
        if int(item["available_quantity"]) <= 0:
            return
        dialog = SaleDialog(self, item, self.database, self._refresh_all)
        self.wait_window(dialog)

    def _return_last_sale(self, item: sqlite3.Row) -> None:
        sale = self.database.last_sale(item["id"])
        if sale is None:
            return
        quantity = int(sale["quantity"])
        total = quantity * float(sale["unit_sale_price"])
        dialog = ConfirmDialog(
            self,
            "Вернуть продажу?",
            f"Вернуть {quantity} шт. от {fmt_date(sale['sold_date'])} "
            f"на сумму {fmt_money(total)}? Вещь снова появится в наличии.",
            confirm_text="Вернуть",
        )
        self.wait_window(dialog)
        if not dialog.result:
            return
        self.database.delete_sale(sale["id"])
        self._refresh_all()

    def _edit_item(self, item: sqlite3.Row) -> None:
        dialog = EditDialog(self, item, self.database, self._refresh_all)
        self.wait_window(dialog)

    def _delete_item(self, item: sqlite3.Row) -> None:
        description = item["description"]
        if len(description) > 70:
            description = description[:67] + "…"
        if int(item["sold_quantity"]) > 0:
            message = (
                f"«{description}», история продаж и фотография "
                f"будут удалены безвозвратно."
            )
        else:
            message = f"«{description}» и её фотография будут удалены безвозвратно."
        dialog = ConfirmDialog(self, "Удалить вещь?", message)
        self.wait_window(dialog)
        if not dialog.result:
            return

        photo = self.database.delete_item(item["id"])
        if photo:
            remove_photo_file(photo)
            self._thumb_cache.pop(photo, None)
        self._refresh_all()

    def _reset_all(self) -> None:
        dialog = ConfirmDialog(
            self,
            "Сбросить все данные?",
            "Все вещи, история продаж и фотографии будут удалены безвозвратно. "
            "Приложение вернётся к пустому состоянию.",
            confirm_text="Сбросить",
        )
        self.wait_window(dialog)
        if not dialog.result:
            return
        self._perform_reset()

    def _perform_reset(self) -> None:
        try:
            self.database.reset_all()
        except sqlite3.Error:
            self._set_form_status("Не удалось сбросить данные", error=True)
            return

        try:
            for name in os.listdir(PHOTOS_DIR):
                path = os.path.join(PHOTOS_DIR, name)
                if os.path.isfile(path):
                    os.remove(path)
        except OSError:
            pass

        self._thumb_cache.clear()
        self.pending_photo = None
        self.active_filter = "all"
        self._update_filter_buttons()

        today = date.today()
        self.year = today.year
        self.month = today.month

        for entry in (self.description_entry, self.purchase_entry, self.sale_entry):
            entry.delete(0, "end")
        self.quantity_entry.delete(0, "end")
        self.quantity_entry.insert(0, "1")
        self._set_form_preview(None)
        self.margin_label.configure(text="Маржа: —")

        self._refresh_all()
        self._set_form_status("Данные сброшены")

    # ------------------------------------------------------------------
    # Обновление данных
    # ------------------------------------------------------------------

    def _refresh_all(self) -> None:
        self._refresh_stats()
        self._refresh_inventory()
        self._refresh_list()

    def _refresh_stats(self) -> None:
        month_name = MONTHS_LOWER[self.month - 1]
        self.month_label.configure(text=f"{MONTHS[self.month - 1]} {self.year}")

        stats = self.database.monthly_stats(self.year, self.month)
        gross = stats["gross"]
        net = stats["net"]
        count = int(stats["count"])

        self.gross_value.configure(text=fmt_money(gross))
        self.net_value.configure(text=fmt_money(net))
        self.sold_value.configure(text=str(count))

        self.gross_sub.configure(text=f"за {month_name} {self.year}")
        if gross > 0:
            margin = net / gross * 100
            self.net_sub.configure(text=f"маржа {margin:.0f}% · минус закупка")
        else:
            self.net_sub.configure(text="выручка минус закупка")
        self.sold_sub.configure(
            text=f"{plural(count, 'штука', 'штуки', 'штук')} за {month_name} {self.year}"
        )

    def _refresh_inventory(self) -> None:
        inventory = self.database.inventory_stats()
        count = int(inventory["count"])
        if count:
            text = (
                f"В наличии {count} шт. "
                f"· закупка {fmt_money(inventory['cost'])}"
            )
        else:
            text = "В наличии пусто"
        self.inventory_label.configure(text=text)

    def _refresh_list(self) -> None:
        for child in self.list_frame.winfo_children():
            child.destroy()

        items = self.database.items(self.active_filter)
        self.list_frame.configure(
            scrollbar_button_color=BORDER if items else BG,
            scrollbar_button_hover_color=MUTED_2 if items else BG,
        )
        if not items:
            self._render_empty_state()
            return

        for item in items:
            self._render_item(item)

    def _render_empty_state(self) -> None:
        holder = ctk.CTkFrame(self.list_frame, fg_color="transparent")
        holder.pack(fill="both", expand=True, pady=56)

        icon_size = (104, 104)
        icon_image = placeholder_image(icon_size, radius=24, bg=CARD_2)
        icon = ctk_photo(icon_image, icon_size)
        holder._icon = icon
        ctk.CTkLabel(holder, text="", image=icon, width=icon_size[0],
                     height=icon_size[1]).pack()

        if self.active_filter == "stock":
            title, hint = "Нет вещей в наличии", "Добавьте новую вещь через форму слева"
        elif self.active_filter == "sold":
            title, hint = "Нет проданных вещей", "Продайте вещь — она появится здесь"
        else:
            title, hint = "Пока ничего нет", "Добавьте первую вещь через форму слева"

        ctk.CTkLabel(
            holder, text=title,
            font=ctk.CTkFont(family=FONT, size=15, weight="bold"),
            text_color=TEXT,
        ).pack(pady=(14, 2))
        ctk.CTkLabel(
            holder, text=hint,
            font=ctk.CTkFont(family=FONT, size=11),
            text_color=MUTED_2,
        ).pack()

    def _item_thumbnail(self, item: sqlite3.Row) -> ctk.CTkImage:
        size = (78, 96)
        key = item["photo"] or "__placeholder__"
        cached = self._thumb_cache.get(key)
        if cached is not None:
            return cached

        if item["photo"]:
            source = os.path.join(PHOTOS_DIR, item["photo"])
            image = rounded_photo(source, size, radius=12)
        else:
            image = placeholder_image(size, radius=12)
        thumbnail = ctk_photo(image, size)
        self._thumb_cache[key] = thumbnail
        return thumbnail

    def _render_item(self, item: sqlite3.Row) -> None:
        purchase = float(item["purchase_price"])
        sale = float(item["sale_price"])
        quantity = int(item["quantity"])
        sold_quantity = int(item["sold_quantity"])
        available = max(0, int(item["available_quantity"]))
        margin = sale - purchase
        percent = f" · {margin / purchase * 100:+.0f}%" if purchase > 0 else ""

        card = ctk.CTkFrame(
            self.list_frame, fg_color=CARD, corner_radius=18,
            border_width=1, border_color=BORDER_SOFT,
        )
        card.pack(fill="x", pady=(0, 10), padx=(0, 6))

        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(fill="x", padx=14, pady=12)
        inner.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            inner, text="", image=self._item_thumbnail(item),
            width=78, height=96,
        ).grid(row=0, column=0, rowspan=4, sticky="nw")

        ctk.CTkLabel(
            inner, text=item["description"], anchor="w", justify="left",
            wraplength=440,
            font=ctk.CTkFont(family=FONT, size=14, weight="bold"),
            text_color=TEXT,
        ).grid(row=0, column=1, sticky="ew", padx=(14, 12))

        ctk.CTkLabel(
            inner,
            text=(
                f"Закупка {fmt_money(purchase)}   ·   "
                f"Продажа {fmt_money(sale)}   ·   "
                f"остаток {available} из {quantity} шт."
            ),
            anchor="w", font=ctk.CTkFont(family=FONT, size=10),
            text_color=MUTED,
        ).grid(row=1, column=1, sticky="ew", padx=(14, 12), pady=(4, 0))

        ctk.CTkLabel(
            inner, text=f"Маржа {fmt_money(margin)}{percent}", anchor="w",
            font=ctk.CTkFont(family=FONT, size=12, weight="bold"),
            text_color=TEXT,
        ).grid(row=2, column=1, sticky="ew", padx=(14, 12), pady=(3, 0))

        status_row = ctk.CTkFrame(inner, fg_color="transparent")
        status_row.grid(row=3, column=1, sticky="w", padx=(14, 12), pady=(8, 0))

        if available > 0:
            ctk.CTkLabel(
                status_row, text=f"  В НАЛИЧИИ · {available} ШТ  ",
                height=23, corner_radius=8,
                fg_color=CARD_2, text_color=MUTED,
                font=ctk.CTkFont(family=FONT, size=9, weight="bold"),
            ).pack(side="left")

        if sold_quantity > 0:
            ctk.CTkLabel(
                status_row, text=f"  ПРОДАНО · {sold_quantity} ШТ  ",
                height=23, corner_radius=8,
                fg_color=WHITE, text_color=BLACK,
                font=ctk.CTkFont(family=FONT, size=9, weight="bold"),
            ).pack(side="left", padx=(6 if available > 0 else 0, 0))

        actions = ctk.CTkFrame(inner, fg_color="transparent")
        actions.grid(row=0, column=2, rowspan=4, sticky="e")

        sold_catalog = self.active_filter == "sold"
        secondary = ctk.CTkFrame(actions, fg_color="transparent")

        if not sold_catalog:
            if available > 0:
                primary_text = "Продать"
                primary_style = dict(
                    fg_color=WHITE, hover_color=WHITE_HOVER, text_color=BLACK,
                    border_width=0,
                )
                primary_command = lambda row=item: self._open_sale_dialog(row)
            else:
                primary_text = "Вернуть"
                primary_style = dict(
                    fg_color="transparent", hover_color=DARK_HOVER, text_color=TEXT,
                    border_width=1, border_color=BORDER,
                )
                primary_command = lambda row=item: self._return_last_sale(row)

            ctk.CTkButton(
                actions, text=primary_text, width=104, height=32, corner_radius=10,
                font=ctk.CTkFont(family=FONT, size=11, weight="bold"),
                command=primary_command,
                **primary_style,
            ).pack(anchor="e")

            secondary.pack(anchor="e", pady=(6, 0))
        else:
            secondary.pack(anchor="e")

        if not sold_catalog and available > 0 and sold_quantity > 0:
            ctk.CTkButton(
                secondary, text="Вернуть", width=58, height=26, corner_radius=9,
                fg_color="transparent", hover_color=DARK_HOVER, text_color=MUTED,
                font=ctk.CTkFont(family=FONT, size=10),
                command=lambda row=item: self._return_last_sale(row),
            ).pack(side="left", padx=(0, 2))

        if not sold_catalog:
            ctk.CTkButton(
                secondary, text="Изменить", width=68, height=26, corner_radius=9,
                fg_color="transparent", hover_color=DARK_HOVER, text_color=MUTED,
                font=ctk.CTkFont(family=FONT, size=10),
                command=lambda row=item: self._edit_item(row),
            ).pack(side="left", padx=(0, 2))

        ctk.CTkButton(
            secondary, text="Удалить", width=64, height=26, corner_radius=9,
            fg_color="transparent", hover_color=DARK_HOVER, text_color=MUTED,
            font=ctk.CTkFont(family=FONT, size=10),
            command=lambda row=item: self._delete_item(row),
        ).pack(side="left")

    # ------------------------------------------------------------------

    def _on_close(self) -> None:
        self.database.close()
        self.destroy()


# --------------------------------------------------------------------------

def main() -> None:
    ctk.set_appearance_mode("dark")
    app = SalesApp()
    app.mainloop()


if __name__ == "__main__":
    main()
