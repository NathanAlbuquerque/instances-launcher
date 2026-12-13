#!/usr/bin/env python3
"""Instances — Gerenciador nativo (GTK4/Libadwaita) de ambientes e modpacks."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Optional

import gi
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from instance_manager import Instance, InstanceManager  # noqa: E402
from launcher_engine import (  # noqa: E402
    get_instance_ram_mb,
    get_instance_version_id,
    get_launcher_settings,
    install_version,
    launch_instance,
    list_installed_versions,
    list_release_mc_versions,
    list_supported_loaders,
    save_instance_launch_config,
    update_launcher_settings,
)
from mod_manager import (  # noqa: E402
    ModEntry,
    add_mod_files,
    delete_mod,
    list_instance_mods,
    toggle_mod,
)
from modpack_installer import (  # noqa: E402
    InstallReport,
    ModpackSearchResult,
    ModpackVersion,
    USER_AGENT,
    export_instance_zip,
    get_curseforge_api_key,
    get_curseforge_versions,
    get_modrinth_versions,
    install_from_remote,
    install_local_archive,
    search_curseforge,
    search_modrinth,
    set_curseforge_api_key,
)

APP_ID = "dev.nemo.MCInstances"
APP_VERSION = "2.2.0"
GITHUB_RELEASES_API = "https://api.github.com/repos/NathanAlbuquerque/instances-launcher/releases/latest"
GITHUB_CONTRIBUTING_URL = "https://github.com/NathanAlbuquerque/instances-launcher/blob/main/CONTRIBUTING.md"
CARD_WIDTH = 304
COVER_W = 304
COVER_H = 160

GITHUB_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" fill="#cbd5e1"><path d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.57.1.78-.25.78-.55 0-.27-.01-1.17-.02-2.12-3.2.7-3.87-1.36-3.87-1.36-.52-1.33-1.28-1.68-1.28-1.68-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.76 2.7 1.25 3.36.96.1-.75.4-1.25.73-1.54-2.55-.29-5.24-1.28-5.24-5.68 0-1.25.45-2.28 1.19-3.08-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.17 1.18a11.03 11.03 0 0 1 5.78 0c2.2-1.49 3.17-1.18 3.17-1.18.63 1.59.23 2.76.11 3.05.74.8 1.19 1.83 1.19 3.08 0 4.41-2.69 5.39-5.25 5.67.41.36.78 1.06.78 2.14 0 1.55-.01 2.79-.01 3.17 0 .31.21.66.79.55A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5Z"/></svg>"""

CSS = b"""
window {
    background-color: @window_bg_color;
}
.section-header {
    font-size: 13px;
    font-weight: 600;
    opacity: 0.65;
    letter-spacing: 0.4px;
}
.instance-card {
    background-color: alpha(@window_fg_color, 0.045);
    border: 1px solid alpha(@window_fg_color, 0.11);
    border-radius: 16px;
    box-shadow: 0 3px 10px rgba(0, 0, 0, 0.16);
    transition: border-color 150ms ease, background-color 150ms ease, box-shadow 150ms ease;
}
.instance-card:hover {
    background-color: alpha(@window_fg_color, 0.075);
    border-color: alpha(@window_fg_color, 0.24);
    box-shadow: 0 6px 16px rgba(0, 0, 0, 0.24);
}
.instance-card-active {
    border: 1.5px solid alpha(#22c55e, 0.68);
    background-color: alpha(#22c55e, 0.025);
    box-shadow: 0 3px 10px rgba(0, 0, 0, 0.18);
}
.instance-card-active:hover {
    border-color: alpha(#4ade80, 0.85);
    background-color: alpha(#22c55e, 0.045);
    box-shadow: 0 6px 16px rgba(0, 0, 0, 0.26);
}
flowboxchild,
flowboxchild:hover,
flowboxchild:active,
flowboxchild:selected {
    background: transparent;
    padding: 0;
    margin: 0;
    border-radius: 16px;
}
.cover-container {
    background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
    border-top-left-radius: 14px;
    border-top-right-radius: 14px;
}
.cover-scrim {
    background: linear-gradient(to bottom, rgba(0,0,0,0.22) 0%, rgba(0,0,0,0.0) 40%, rgba(0,0,0,0.45) 100%);
}
.badge-active {
    background-color: rgba(22, 163, 74, 0.94);
    color: #ffffff;
    font-weight: 700;
    font-size: 11px;
    padding: 4px 10px;
    border-radius: 999px;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.35);
}
.badge-mods {
    background-color: rgba(15, 23, 42, 0.78);
    color: #f8fafc;
    border: 1px solid rgba(255, 255, 255, 0.16);
    font-weight: 600;
    font-size: 11px;
    padding: 3px 9px;
    border-radius: 999px;
}
.card-title {
    font-size: 15px;
    font-weight: 700;
}
.card-desc {
    opacity: 0.72;
    font-size: 12.5px;
}
.card-btn {
    border-radius: 9px;
}
.preview-box {
    background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
    border-radius: 12px;
    border: 1px solid alpha(@window_fg_color, 0.14);
}
.pack-row {
    background-color: alpha(@window_fg_color, 0.04);
    border: 1px solid alpha(@window_fg_color, 0.09);
    border-radius: 12px;
    padding: 12px;
    margin-bottom: 10px;
}
.pack-row:hover {
    background-color: alpha(@window_fg_color, 0.07);
    border-color: alpha(@window_fg_color, 0.18);
}
.pack-meta {
    opacity: 0.68;
    font-size: 12px;
}
.thumb-box {
    background: #1e293b;
    border-radius: 10px;
}
.mod-row-disabled {
    opacity: 0.56;
}
.mod-pill {
    background-color: alpha(@window_fg_color, 0.09);
    font-size: 11px;
    font-weight: 600;
    padding: 2px 7px;
    border-radius: 999px;
}
.mod-file {
    opacity: 0.55;
    font-size: 11px;
    font-family: monospace;
}
.console-view {
    font-family: monospace;
    font-size: 12px;
    padding: 10px;
}
.splash-bg {
    background: radial-gradient(circle at 50% 42%, rgba(99, 102, 241, 0.16) 0%, rgba(15, 23, 42, 0.0) 62%);
}
.splash-title {
    font-size: 28px;
    font-weight: 800;
    letter-spacing: 0.6px;
}
.splash-sub {
    font-size: 13px;
    opacity: 0.68;
    letter-spacing: 0.3px;
}
.splash-bar {
    min-width: 180px;
    min-height: 4px;
    border-radius: 999px;
}
.footer-bar {
    border-top: 1px solid alpha(@window_fg_color, 0.08);
    padding: 6px 18px;
}
.footer-text {
    font-size: 11.5px;
    opacity: 0.62;
}
.popover-menu-btn {
    padding: 6px 10px;
    border-radius: 8px;
}
.playtime-meta {
    font-size: 11.5px;
    opacity: 0.58;
}
.update-pill {
    background-color: rgba(22, 163, 74, 0.18);
    color: #4ade80;
    border: 1px solid rgba(74, 222, 128, 0.45);
    font-size: 11.5px;
    font-weight: 600;
    padding: 2px 10px;
    border-radius: 999px;
}
"""


def parse_semver(tag: str) -> tuple[int, ...]:
    nums = []
    for part in tag.lstrip("vV").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    return tuple(nums)


def check_latest_release() -> Optional[tuple[str, str]]:
    """Consulta a última release no GitHub e retorna (tag, url) se for mais nova que APP_VERSION."""
    try:
        req = urllib.request.Request(
            GITHUB_RELEASES_API,
            headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        tag = str(data.get("tag_name") or "").strip()
        url = str(data.get("html_url") or "").strip()
        if tag and url and parse_semver(tag) > parse_semver(APP_VERSION):
            return tag, url
    except Exception:
        pass
    return None


def format_playtime(seconds: int) -> str:
    if seconds <= 0:
        return ""
    mins = seconds // 60
    if mins < 1:
        return "< 1 min"
    if mins < 60:
        return f"{mins} min"
    hours, rem = divmod(mins, 60)
    return f"{hours}h {rem:02d}m" if rem else f"{hours}h"


def format_last_played(iso_str: str) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str)
        days = (datetime.now().date() - dt.date()).days
        if days <= 0:
            return "hoje"
        if days == 1:
            return "ontem"
        if days < 30:
            return f"há {days} dias"
        return dt.strftime("%d/%m/%Y")
    except Exception:
        return ""


def make_github_icon(size: int = 16) -> Gtk.Picture:
    tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(GITHUB_SVG))
    pic = Gtk.Picture.new_for_paintable(tex)
    pic.set_size_request(size, size)
    pic.set_can_shrink(True)
    pic.set_valign(Gtk.Align.CENTER)
    return pic


def open_url(url: str) -> None:
    subprocess.Popen(["xdg-open", url])


def format_downloads(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


def format_size(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n} B"


def build_cover_texture(image_path: str, width: int = COVER_W * 2, height: int = COVER_H * 2) -> Optional[Gdk.Texture]:
    """Renderiza uma capa 2x HiDPI perfeitamente recortada sem distorcer."""
    if not image_path or not Path(image_path).is_file():
        return None
    try:
        with Image.open(image_path) as raw:
            img = raw.convert("RGBA")
            w, h = img.size
            aspect = w / max(h, 1)

            if (0.85 <= aspect <= 1.18) or w < 220 or h < 160:
                bg = ImageOps.fit(img.convert("RGB"), (width, height), method=Image.Resampling.BICUBIC)
                bg = bg.filter(ImageFilter.GaussianBlur(radius=28))
                bg = ImageEnhance.Brightness(bg).enhance(0.42)
                canvas = bg.convert("RGBA")

                icon_size = int(height * 0.68)
                resample = Image.Resampling.NEAREST if max(w, h) <= 64 else Image.Resampling.LANCZOS
                fg = ImageOps.fit(img, (icon_size, icon_size), method=resample)

                mask = Image.new("L", (icon_size, icon_size), 0)
                draw = ImageDraw.Draw(mask)
                draw.rounded_rectangle((0, 0, icon_size - 1, icon_size - 1), radius=24, fill=255)

                shadow = Image.new("RGBA", (icon_size + 16, icon_size + 16), (0, 0, 0, 0))
                sdraw = ImageDraw.Draw(shadow)
                sdraw.rounded_rectangle((8, 8, icon_size + 7, icon_size + 7), radius=24, fill=(0, 0, 0, 110))
                shadow = shadow.filter(ImageFilter.GaussianBlur(radius=8))

                x = (width - icon_size) // 2
                y = (height - icon_size) // 2
                canvas.alpha_composite(shadow, (x - 8, y - 4))
                canvas.paste(fg, (x, y), mask)
                out = canvas.convert("RGB")
            else:
                out = ImageOps.fit(img.convert("RGB"), (width, height), method=Image.Resampling.LANCZOS)

            buf = io.BytesIO()
            out.save(buf, format="PNG")
            return Gdk.Texture.new_from_bytes(GLib.Bytes.new(buf.getvalue()))
    except Exception:
        return None


def build_thumb_texture_from_bytes(raw_bytes: bytes, size: int = 112) -> Optional[Gdk.Texture]:
    try:
        with Image.open(io.BytesIO(raw_bytes)) as raw:
            img = ImageOps.fit(raw.convert("RGBA"), (size, size), method=Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return Gdk.Texture.new_from_bytes(GLib.Bytes.new(buf.getvalue()))
    except Exception:
        return None


class ModManagerWindow(Adw.Window):
    """Gerenciador de mods estilo Mod Menu para uma instância."""

    def __init__(self, parent: MainWindow, instance: Instance) -> None:
        super().__init__(
            transient_for=parent,
            modal=False,
            default_width=900,
            default_height=650,
            title=f"Mods — {instance.name}",
        )
        self.main_win = parent
        self.instance = instance
        self.entries: list[ModEntry] = []
        self._row_widgets: list[tuple[ModEntry, Gtk.Widget]] = []
        self._load_token = 0

        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.toast_overlay.set_child(root)

        header = Adw.HeaderBar()
        self.title_widget = Adw.WindowTitle(title=f"Mods — {instance.name}", subtitle="Carregando…")
        header.set_title_widget(self.title_widget)

        add_btn = Gtk.Button()
        add_btn.add_css_class("suggested-action")
        add_box = Gtk.Box(spacing=6)
        add_box.append(Gtk.Image.new_from_icon_name("list-add-symbolic"))
        add_box.append(Gtk.Label(label="Adicionar .jar"))
        add_btn.set_child(add_box)
        add_btn.connect("clicked", self._on_add_mods)
        header.pack_start(add_btn)

        folder_btn = Gtk.Button.new_from_icon_name("folder-open-symbolic")
        folder_btn.set_tooltip_text("Abrir pasta mods/")
        folder_btn.connect("clicked", self._on_open_mods_folder)
        header.pack_end(folder_btn)

        refresh_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        refresh_btn.set_tooltip_text("Recarregar lista de mods")
        refresh_btn.connect("clicked", lambda *_: self.reload())
        header.pack_end(refresh_btn)

        root.append(header)

        # Barra de busca + filtro de status
        bar = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=10,
            margin_top=12,
            margin_bottom=10,
            margin_start=16,
            margin_end=16,
        )
        self.search_entry = Gtk.SearchEntry(placeholder_text="Filtrar por nome, modId, descrição ou arquivo…")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", lambda *_: self._apply_filters())
        bar.append(self.search_entry)

        self.status_dd = Gtk.DropDown.new_from_strings(["Todos", "Ativos", "Desativados"])
        self.status_dd.connect("notify::selected", lambda *_: self._apply_filters())
        bar.append(self.status_dd)

        self.count_lbl = Gtk.Label(label="")
        self.count_lbl.add_css_class("pack-meta")
        bar.append(self.count_lbl)

        root.append(bar)

        # Conteúdo
        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        root.append(self.stack)

        loading = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=10,
            valign=Gtk.Align.CENTER,
            halign=Gtk.Align.CENTER,
        )
        sp = Gtk.Spinner(spinning=True)
        sp.set_size_request(34, 34)
        loading.append(sp)
        loading.append(Gtk.Label(label="Lendo metadados dos mods…"))
        self.stack.add_named(loading, "loading")

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.list_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=0,
            margin_top=4,
            margin_bottom=16,
            margin_start=16,
            margin_end=16,
        )
        scrolled.set_child(self.list_box)
        self.stack.add_named(scrolled, "list")

        self.empty_lbl = Gtk.Label(
            label="Nenhum mod encontrado nesta instância. Use 'Adicionar .jar' para instalar.",
            wrap=True,
            margin_start=24,
            margin_end=24,
        )
        self.empty_lbl.add_css_class("pack-meta")
        self.stack.add_named(self.empty_lbl, "empty")

        self.reload()

    def _toast(self, msg: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast.new(msg))

    def _update_header_counts(self) -> None:
        total = len(self.entries)
        active = sum(1 for m in self.entries if m.enabled)
        disabled = total - active
        sub = f"{total} mods • {active} ativos"
        if disabled:
            sub += f" • {disabled} desativados"
        self.title_widget.set_subtitle(sub)

    def reload(self) -> None:
        self._load_token += 1
        token = self._load_token
        self.stack.set_visible_child_name("loading")

        def worker() -> None:
            entries = list_instance_mods(self.instance.path)
            GLib.idle_add(self._populate, token, entries)

        threading.Thread(target=worker, daemon=True).start()

    def _populate(self, token: int, entries: list[ModEntry]) -> None:
        if token != self._load_token:
            return
        self.entries = entries
        self._row_widgets.clear()
        while child := self.list_box.get_first_child():
            self.list_box.remove(child)

        self._update_header_counts()
        if not entries:
            self.count_lbl.set_text("0 mods")
            self.stack.set_visible_child_name("empty")
            return

        for mod in entries:
            row = self._build_mod_row(mod)
            self._row_widgets.append((mod, row))
            self.list_box.append(row)

        self.stack.set_visible_child_name("list")
        self._apply_filters()

    def _build_mod_row(self, mod: ModEntry) -> Gtk.Widget:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.add_css_class("pack-row")
        if not mod.enabled:
            row.add_css_class("mod-row-disabled")

        # Ícone 44x44
        icon_box = Gtk.Box()
        icon_box.add_css_class("thumb-box")
        icon_box.set_size_request(44, 44)
        icon_box.set_hexpand(False)
        icon_box.set_vexpand(False)
        icon_box.set_halign(Gtk.Align.START)
        icon_box.set_valign(Gtk.Align.CENTER)
        icon_box.set_overflow(Gtk.Overflow.HIDDEN)

        tex = build_thumb_texture_from_bytes(mod.icon_bytes, size=88) if mod.icon_bytes else None
        if tex is not None:
            pic = Gtk.Picture.new_for_paintable(tex)
            pic.set_size_request(44, 44)
            pic.set_content_fit(Gtk.ContentFit.COVER)
            icon_box.append(pic)
        else:
            ph = Gtk.Image.new_from_icon_name("application-x-addon-symbolic")
            ph.set_pixel_size(24)
            ph.set_size_request(44, 44)
            ph.set_opacity(0.6)
            ph.set_halign(Gtk.Align.CENTER)
            ph.set_valign(Gtk.Align.CENTER)
            icon_box.append(ph)
        row.append(icon_box)

        # Info central
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        info.set_hexpand(True)

        top_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        name_lbl = Gtk.Label(label=mod.name, xalign=0)
        name_lbl.add_css_class("card-title")
        name_lbl.set_ellipsize(3)
        top_line.append(name_lbl)

        if mod.version:
            ver_lbl = Gtk.Label(label=mod.version[:24])
            ver_lbl.add_css_class("mod-pill")
            top_line.append(ver_lbl)

        loader_lbl = Gtk.Label(label=mod.loader)
        loader_lbl.add_css_class("mod-pill")
        top_line.append(loader_lbl)

        size_lbl = Gtk.Label(label=format_size(mod.size_bytes))
        size_lbl.add_css_class("pack-meta")
        top_line.append(size_lbl)
        info.append(top_line)

        if mod.description:
            desc_lbl = Gtk.Label(label=mod.description, xalign=0)
            desc_lbl.add_css_class("card-desc")
            desc_lbl.set_ellipsize(3)
            desc_lbl.set_max_width_chars(72)
            info.append(desc_lbl)

        file_lbl = Gtk.Label(label=mod.filename, xalign=0)
        file_lbl.add_css_class("mod-file")
        file_lbl.set_ellipsize(3)
        info.append(file_lbl)

        row.append(info)

        # Controles à direita: Switch + Excluir
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, valign=Gtk.Align.CENTER)

        sw = Gtk.Switch()
        sw.set_active(mod.enabled)
        sw.set_valign(Gtk.Align.CENTER)
        sw.set_tooltip_text("Ativar / Desativar mod")

        def on_switch_state(switch: Gtk.Switch, state: bool) -> bool:
            try:
                toggle_mod(mod, state)
            except Exception as exc:
                self._toast(f"Erro: {exc}")
                return True
            if state:
                row.remove_css_class("mod-row-disabled")
            else:
                row.add_css_class("mod-row-disabled")
            file_lbl.set_text(mod.filename)
            self._update_header_counts()
            self._apply_filters()
            self.main_win.refresh()
            return False

        sw.connect("state-set", on_switch_state)
        controls.append(sw)

        del_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
        del_btn.add_css_class("flat")
        del_btn.set_tooltip_text("Excluir mod permanentemente")
        del_btn.connect("clicked", lambda *_, m=mod, r=row: self._on_delete_mod(m, r))
        controls.append(del_btn)

        row.append(controls)
        return row

    def _apply_filters(self) -> None:
        q = self.search_entry.get_text().strip().lower()
        item = self.status_dd.get_selected_item()
        status = item.get_string() if item else "Todos"

        shown = 0
        for mod, row in self._row_widgets:
            ok_status = (
                status == "Todos"
                or (status == "Ativos" and mod.enabled)
                or (status == "Desativados" and not mod.enabled)
            )
            if ok_status and q:
                hay = f"{mod.name} {mod.mod_id} {mod.filename} {mod.description}".lower()
                ok_query = q in hay
            else:
                ok_query = True
            vis = ok_status and ok_query
            row.set_visible(vis)
            if vis:
                shown += 1

        self.count_lbl.set_text(f"{shown} de {len(self.entries)}")

    def _on_delete_mod(self, mod: ModEntry, row: Gtk.Widget) -> None:
        dlg = Adw.MessageDialog(
            transient_for=self,
            heading=f"Excluir '{mod.name}'?",
            body=f"O arquivo {mod.filename} será removido da pasta mods/ desta instância.",
        )
        dlg.add_response("cancel", "Cancelar")
        dlg.add_response("delete", "Excluir")
        dlg.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("cancel")

        def on_resp(_d, resp: str) -> None:
            if resp != "delete":
                return
            try:
                delete_mod(mod)
            except Exception as exc:
                self._toast(f"Erro ao excluir: {exc}")
                return
            self.list_box.remove(row)
            self.entries = [e for e in self.entries if e is not mod]
            self._row_widgets = [(m, r) for (m, r) in self._row_widgets if m is not mod]
            self._update_header_counts()
            self._apply_filters()
            self.main_win.refresh()
            self._toast(f"Mod '{mod.name}' excluído.")

        dlg.connect("response", on_resp)
        dlg.present()

    def _on_add_mods(self, *_args) -> None:
        dialog = Gtk.FileDialog(title="Selecionar mods (.jar)")
        flt = Gtk.FileFilter()
        flt.set_name("Mods (.jar)")
        flt.add_pattern("*.jar")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dialog.set_filters(filters)
        dialog.set_default_filter(flt)
        dialog.open_multiple(self, None, self._on_mods_chosen)

    def _on_mods_chosen(self, dialog: Gtk.FileDialog, result) -> None:
        try:
            files = dialog.open_multiple_finish(result)
        except Exception:
            return
        if not files:
            return
        paths = []
        for i in range(files.get_n_items()):
            gf = files.get_item(i)
            if gf and gf.get_path():
                paths.append(Path(gf.get_path()))
        if not paths:
            return
        added = add_mod_files(self.instance.path, paths)
        self.reload()
        self.main_win.refresh()
        self._toast(f"{added} mod(s) adicionado(s)!")

    def _on_open_mods_folder(self, *_args) -> None:
        mods_dir = self.instance.path / "mods"
        mods_dir.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(["xdg-open", str(mods_dir)])


class ExportInstanceDialog(Adw.Window):
    """Opções para exportar uma instância em .zip (backup ou envio para amigo)."""

    def __init__(self, parent: MainWindow, instance: Instance) -> None:
        super().__init__(
            transient_for=parent,
            modal=True,
            default_width=460,
            default_height=340,
            resizable=False,
            title=f"Exportar — {instance.name}",
        )
        self.main_win = parent
        self.instance = instance

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(root)

        header = Adw.HeaderBar()
        header.set_show_start_title_buttons(False)
        header.set_show_end_title_buttons(False)

        cancel_btn = Gtk.Button(label="Cancelar")
        cancel_btn.connect("clicked", lambda *_: self.close())
        header.pack_start(cancel_btn)

        export_btn = Gtk.Button(label="Exportar .zip…")
        export_btn.add_css_class("suggested-action")
        export_btn.connect("clicked", self._on_choose_dest)
        header.pack_end(export_btn)
        root.append(header)

        body = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            margin_top=18,
            margin_bottom=18,
            margin_start=18,
            margin_end=18,
        )
        root.append(body)

        group = Adw.PreferencesGroup(
            title="O que incluir no pacote",
            description=(
                "Mods, configs, kubejs, resourcepacks, shaderpacks, nome, descrição e capa são "
                "incluídos automaticamente. Arquivos compartilhados (versions/assets/libraries) e logs ficam de fora."
            ),
        )

        self.saves_row = Adw.SwitchRow(
            title="Incluir mundos (saves/)",
            subtitle="Marque para backup completo; deixe desligado ao enviar para um amigo",
        )
        self.saves_row.set_active(False)
        group.add(self.saves_row)

        self.personal_row = Adw.SwitchRow(
            title="Incluir configs pessoais",
            subtitle="Inclui options.txt, lista de servidores (servers.dat) e waypoints do mapa",
        )
        self.personal_row.set_active(False)
        group.add(self.personal_row)

        body.append(group)

    def _on_choose_dest(self, *_args) -> None:
        dialog = Gtk.FileDialog(title="Salvar pacote da instância")
        dialog.set_initial_name(f"{self.instance.id}.zip")
        downloads = Path.home() / "Downloads"
        if downloads.is_dir():
            dialog.set_initial_folder(Gio.File.new_for_path(str(downloads)))
        flt = Gtk.FileFilter()
        flt.set_name("Pacote de instância (.zip)")
        flt.add_pattern("*.zip")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dialog.set_filters(filters)
        dialog.set_default_filter(flt)
        dialog.save(self, None, self._on_dest_chosen)

    def _on_dest_chosen(self, dialog: Gtk.FileDialog, result) -> None:
        try:
            gfile = dialog.save_finish(result)
        except Exception:
            return
        if not gfile or not gfile.get_path():
            return
        out_path = Path(gfile.get_path())
        if out_path.suffix.lower() != ".zip":
            out_path = out_path.with_suffix(".zip")

        include_saves = self.saves_row.get_active()
        include_personal = self.personal_row.get_active()
        self.close()

        prog = InstallProgressDialog(self.main_win, f"Exportando {self.instance.name}")
        prog.present()

        def worker() -> None:
            try:
                count, size_b = export_instance_zip(
                    self.instance,
                    out_path,
                    include_saves=include_saves,
                    include_personal=include_personal,
                    progress=lambda f, m: GLib.idle_add(prog.update_progress, f, m),
                )
                GLib.idle_add(self._on_done, prog, out_path, count, size_b, None)
            except Exception as exc:
                GLib.idle_add(self._on_done, prog, out_path, 0, 0, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_done(
        self,
        prog: InstallProgressDialog,
        out_path: Path,
        count: int,
        size_b: int,
        err: Optional[str],
    ) -> None:
        prog.close()
        if err:
            self.main_win.show_error("Erro ao exportar instância", err)
            return
        dlg = Adw.MessageDialog(
            transient_for=self.main_win,
            heading="Instância exportada!",
            body=(
                f"Arquivo salvo em:\n{out_path}\n\n"
                f"• Arquivos incluídos: {count}\n"
                f"• Tamanho: {format_size(size_b)}\n\n"
                "Para instalar em outro PC, basta abrir o app Instances e usar o botão Importar."
            ),
        )
        dlg.add_response("open", "Abrir pasta")
        dlg.add_response("ok", "OK")
        dlg.set_default_response("ok")

        def on_resp(_d, resp: str) -> None:
            if resp == "open":
                subprocess.Popen(["xdg-open", str(out_path.parent)])

        dlg.connect("response", on_resp)
        dlg.present()


class GameConsoleWindow(Adw.Window):
    """Console de logs ao vivo do jogo em execução com detecção de crash."""

    def __init__(
        self,
        parent: MainWindow,
        manager: InstanceManager,
        inst: Instance,
        version_id: str,
        ram_mb: int,
        proc: subprocess.Popen,
    ) -> None:
        super().__init__(
            transient_for=parent,
            modal=False,
            default_width=820,
            default_height=500,
            title=f"Console — {inst.name}",
        )
        self.main_win = parent
        self.manager = manager
        self.inst = inst
        self.proc = proc
        self._start_mono = time.monotonic()
        self._lines: list[str] = []

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(root)

        header = Adw.HeaderBar()
        self.title_w = Adw.WindowTitle(
            title=f"{inst.name} ({version_id})",
            subtitle=f"Rodando • {ram_mb} MB RAM • PID {proc.pid}",
        )
        header.set_title_widget(self.title_w)

        copy_btn = Gtk.Button(label="Copiar log")
        copy_btn.connect("clicked", self._on_copy)
        header.pack_start(copy_btn)

        self.stop_btn = Gtk.Button(label="Encerrar")
        self.stop_btn.add_css_class("destructive-action")
        self.stop_btn.connect("clicked", self._on_stop)
        header.pack_end(self.stop_btn)

        root.append(header)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_hexpand(True)
        self.text_view = Gtk.TextView(editable=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.text_view.add_css_class("console-view")
        self.buf = self.text_view.get_buffer()
        scrolled.set_child(self.text_view)
        root.append(scrolled)

        threading.Thread(target=self._reader_loop, daemon=True).start()

    def _append_line(self, line: str) -> None:
        self._lines.append(line)
        if len(self._lines) > 2500:
            self._lines = self._lines[-2000:]
        end_iter = self.buf.get_end_iter()
        self.buf.insert(end_iter, line)
        mark = self.buf.create_mark(None, self.buf.get_end_iter(), False)
        self.text_view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)

    def _reader_loop(self) -> None:
        if self.proc.stdout:
            for line in self.proc.stdout:
                GLib.idle_add(self._append_line, line)
        rc = self.proc.wait()
        GLib.idle_add(self._on_exit, rc)

    def _on_exit(self, rc: int) -> None:
        elapsed = int(time.monotonic() - self._start_mono)
        try:
            self.manager.record_play_session(self.inst.id, elapsed)
            self.main_win.refresh()
        except Exception:
            pass
        self.stop_btn.set_sensitive(False)
        dur = format_playtime(elapsed)
        suffix = f" • Sessão: {dur}" if dur else ""
        if rc == 0:
            self.title_w.set_subtitle(f"Encerrado normalmente (código 0){suffix}")
        else:
            self.title_w.set_subtitle(f"Encerrado com erro / crash (código {rc}){suffix}")

    def _on_stop(self, *_args) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()

    def _on_copy(self, *_args) -> None:
        disp = Gdk.Display.get_default()
        if disp:
            disp.get_clipboard().set("".join(self._lines))


class VersionManagerDialog(Adw.Window):
    """Gerenciador para instalar versões Vanilla, Forge, NeoForge, Fabric e Quilt."""

    def __init__(self, parent: MainWindow) -> None:
        super().__init__(
            transient_for=parent,
            modal=True,
            default_width=520,
            default_height=460,
            title="Gerenciador de Versões",
        )
        self.main_win = parent

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(root)
        root.append(Adw.HeaderBar())

        body = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=16,
            margin_top=18,
            margin_bottom=18,
            margin_start=18,
            margin_end=18,
        )
        root.append(body)

        install_group = Adw.PreferencesGroup(
            title="Instalar nova versão",
            description="As versões são compartilhadas em ~/.minecraft-shared/versions entre todas as instâncias.",
        )

        self.mc_versions = list_release_mc_versions(limit=25)
        self.mc_row = Adw.ComboRow(title="Versão do Minecraft")
        self.mc_row.set_model(Gtk.StringList.new(self.mc_versions))
        if "1.20.1" in self.mc_versions:
            self.mc_row.set_selected(self.mc_versions.index("1.20.1"))
        install_group.add(self.mc_row)

        self.loaders = list_supported_loaders()
        self.loader_row = Adw.ComboRow(title="Mod Loader")
        self.loader_row.set_model(Gtk.StringList.new(self.loaders))
        install_group.add(self.loader_row)

        body.append(install_group)

        install_btn = Gtk.Button(label="Instalar versão selecionada")
        install_btn.add_css_class("suggested-action")
        install_btn.connect("clicked", self._on_install)
        body.append(install_btn)

        # Lista de versões já instaladas
        installed_group = Adw.PreferencesGroup(title="Versões já instaladas")
        self.installed_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        installed_group.add(self.installed_box)
        body.append(installed_group)
        self._refresh_installed()

    def _refresh_installed(self) -> None:
        while ch := self.installed_box.get_first_child():
            self.installed_box.remove(ch)
        vers = list_installed_versions()
        if not vers:
            lbl = Gtk.Label(label="Nenhuma versão instalada ainda.", xalign=0)
            lbl.add_css_class("pack-meta")
            self.installed_box.append(lbl)
            return
        for v in vers:
            row = Adw.ActionRow(title=v)
            self.installed_box.append(row)

    def _on_install(self, *_args) -> None:
        mc_ver = self.mc_versions[self.mc_row.get_selected()]
        loader = self.loaders[self.loader_row.get_selected()]
        prog = InstallProgressDialog(self, f"Instalando {loader} {mc_ver}")
        prog.present()

        def worker() -> None:
            try:
                vid = install_version(
                    mc_ver,
                    loader,
                    progress=lambda f, m: GLib.idle_add(prog.update_progress, f, m),
                )
                GLib.idle_add(self._on_done, prog, vid, None)
            except Exception as exc:
                GLib.idle_add(self._on_done, prog, None, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_done(self, prog: InstallProgressDialog, vid: Optional[str], err: Optional[str]) -> None:
        prog.close()
        if err:
            self.main_win.show_error("Erro ao instalar versão", err)
            return
        self._refresh_installed()
        self.main_win.show_toast(f"Versão '{vid}' instalada com sucesso!")


class SettingsDialog(Adw.Window):
    """Configurações globais do Launcher (nick, RAM padrão, GPU, GameMode e CurseForge API Key)."""

    def __init__(self, parent: Gtk.Window, on_saved) -> None:
        super().__init__(
            transient_for=parent,
            modal=True,
            default_width=480,
            default_height=460,
            resizable=False,
            title="Configurações",
        )
        self.on_saved = on_saved
        cfg = get_launcher_settings()

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(root)

        header = Adw.HeaderBar()
        header.set_show_start_title_buttons(False)
        header.set_show_end_title_buttons(False)

        cancel_btn = Gtk.Button(label="Fechar")
        cancel_btn.connect("clicked", lambda *_: self.close())
        header.pack_start(cancel_btn)

        save_btn = Gtk.Button(label="Salvar")
        save_btn.add_css_class("suggested-action")
        save_btn.connect("clicked", self._on_save)
        header.pack_end(save_btn)
        root.append(header)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        root.append(scrolled)

        body = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=16,
            margin_top=18,
            margin_bottom=18,
            margin_start=18,
            margin_end=18,
        )
        scrolled.set_child(body)

        player_group = Adw.PreferencesGroup(title="Jogador e Desempenho")
        self.nick_row = Adw.EntryRow(title="Nick (modo offline)")
        self.nick_row.set_text(str(cfg.get("username") or "NRAlbukas"))
        player_group.add(self.nick_row)

        self.ram_row = Adw.SpinRow.new_with_range(2048, 12288, 512)
        self.ram_row.set_title("RAM padrão (MB)")
        self.ram_row.set_subtitle("Recomendado: 6144 a 8192 MB para modpacks grandes")
        self.ram_row.set_value(int(cfg.get("default_ram_mb") or 7168))
        player_group.add(self.ram_row)

        self.gpu_row = Adw.SwitchRow(
            title="Usar GPU dedicada NVIDIA (PRIME)",
            subtitle="Ativa GeForce 940MX automaticamente ao iniciar o jogo",
        )
        self.gpu_row.set_active(bool(cfg.get("use_discrete_gpu", True)))
        player_group.add(self.gpu_row)

        self.gm_row = Adw.SwitchRow(
            title="Usar GameMode",
            subtitle="Otimiza prioridade de CPU durante o jogo (gamemoderun)",
        )
        self.gm_row.set_active(bool(cfg.get("use_gamemode", True)))
        player_group.add(self.gm_row)
        body.append(player_group)

        cf_group = Adw.PreferencesGroup(
            title="Integração CurseForge",
            description="O Modrinth funciona sem chave. Cole abaixo sua API Key gratuita de console.curseforge.com.",
        )
        self.key_row = Adw.PasswordEntryRow(title="CurseForge API Key")
        self.key_row.set_text(get_curseforge_api_key())
        cf_group.add(self.key_row)
        body.append(cf_group)

        about_group = Adw.PreferencesGroup(title="Sobre")
        ver_row = Adw.ActionRow(
            title="Instances Launcher",
            subtitle=f"Versão {APP_VERSION}",
        )
        gh_btn = Gtk.Button()
        gh_btn.add_css_class("flat")
        gh_btn.set_valign(Gtk.Align.CENTER)
        gh_btn.set_tooltip_text("Abrir guia de contribuição no GitHub")
        gh_box = Gtk.Box(spacing=6)
        gh_box.append(make_github_icon(16))
        gh_box.append(Gtk.Label(label="Contribuir"))
        gh_btn.set_child(gh_box)
        gh_btn.connect("clicked", lambda *_: open_url(GITHUB_CONTRIBUTING_URL))
        ver_row.add_suffix(gh_btn)
        about_group.add(ver_row)
        body.append(about_group)

    def _on_save(self, *_args) -> None:
        update_launcher_settings(
            username=self.nick_row.get_text().strip() or "NRAlbukas",
            default_ram_mb=int(self.ram_row.get_value()),
            use_discrete_gpu=self.gpu_row.get_active(),
            use_gamemode=self.gm_row.get_active(),
        )
        set_curseforge_api_key(self.key_row.get_text())
        self.on_saved()
        self.close()


class InstallProgressDialog(Adw.Window):
    """Janela de progresso para instalação de modpacks em segundo plano."""

    def __init__(self, parent: Gtk.Window, title: str) -> None:
        super().__init__(
            transient_for=parent,
            modal=True,
            default_width=440,
            default_height=180,
            resizable=False,
            deletable=False,
            title=title,
        )
        root = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            margin_top=24,
            margin_bottom=24,
            margin_start=24,
            margin_end=24,
            valign=Gtk.Align.CENTER,
        )
        self.set_content(root)

        self.title_lbl = Gtk.Label(label=title, xalign=0)
        self.title_lbl.add_css_class("card-title")
        root.append(self.title_lbl)

        self.progress = Gtk.ProgressBar()
        self.progress.set_show_text(True)
        root.append(self.progress)

        self.status_lbl = Gtk.Label(label="Preparando…", xalign=0, wrap=True)
        self.status_lbl.add_css_class("pack-meta")
        root.append(self.status_lbl)

    def update_progress(self, fraction: float, message: str) -> None:
        self.progress.set_fraction(max(0.0, min(1.0, fraction)))
        self.status_lbl.set_text(message)


class VersionPickerDialog(Adw.Window):
    """Seleciona a versão do modpack antes de instalar."""

    def __init__(
        self,
        parent: Gtk.Window,
        modpack: ModpackSearchResult,
        mc_filter: str,
        loader_filter: str,
        on_install,
    ) -> None:
        super().__init__(
            transient_for=parent,
            modal=True,
            default_width=520,
            default_height=460,
            title=f"Versões — {modpack.title}",
        )
        self.modpack = modpack
        self.on_install = on_install

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(root)

        header = Adw.HeaderBar()
        root.append(header)

        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        root.append(self.stack)

        # Loading
        loading_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=10,
            valign=Gtk.Align.CENTER,
            halign=Gtk.Align.CENTER,
        )
        spinner = Gtk.Spinner(spinning=True)
        spinner.set_size_request(32, 32)
        loading_box.append(spinner)
        loading_box.append(Gtk.Label(label="Carregando versões…"))
        self.stack.add_named(loading_box, "loading")

        # List
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        self.list_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            margin_top=14,
            margin_bottom=14,
            margin_start=16,
            margin_end=16,
        )
        scrolled.set_child(self.list_box)
        self.stack.add_named(scrolled, "list")

        # Error/empty
        self.msg_lbl = Gtk.Label(wrap=True, margin_start=20, margin_end=20)
        self.stack.add_named(self.msg_lbl, "msg")

        self.stack.set_visible_child_name("loading")

        def worker() -> None:
            try:
                if modpack.source == "modrinth":
                    vers = get_modrinth_versions(modpack.project_id, mc_filter, loader_filter)
                else:
                    vers = get_curseforge_versions(modpack.project_id, mc_filter, loader_filter)
                GLib.idle_add(self._populate, vers)
            except Exception as exc:
                GLib.idle_add(self._show_msg, f"Erro ao buscar versões: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _show_msg(self, text: str) -> None:
        self.msg_lbl.set_text(text)
        self.stack.set_visible_child_name("msg")

    def _populate(self, versions: list[ModpackVersion]) -> None:
        if not versions:
            self._show_msg("Nenhuma versão encontrada para os filtros selecionados.")
            return
        for ver in versions:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("pack-row")

            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            info.set_hexpand(True)
            title = Gtk.Label(label=ver.name, xalign=0)
            title.add_css_class("card-title")
            title.set_ellipsize(3)
            info.append(title)

            gvs = ", ".join(ver.game_versions[:3])
            lds = ", ".join(l.title() for l in ver.loaders)
            meta_parts = [p for p in (gvs, lds, ver.date_published) if p]
            meta = Gtk.Label(label=" • ".join(meta_parts), xalign=0)
            meta.add_css_class("pack-meta")
            info.append(meta)
            row.append(info)

            btn = Gtk.Button(label="Instalar")
            btn.add_css_class("suggested-action")
            btn.set_valign(Gtk.Align.CENTER)
            btn.connect("clicked", lambda *_, v=ver: self._choose(v))
            row.append(btn)

            self.list_box.append(row)
        self.stack.set_visible_child_name("list")

    def _choose(self, ver: ModpackVersion) -> None:
        self.close()
        self.on_install(self.modpack, ver)


class ModpackExplorerWindow(Adw.Window):
    """Explorador integrado de Modpacks (Modrinth + CurseForge)."""

    def __init__(self, parent: MainWindow, manager: InstanceManager) -> None:
        super().__init__(
            transient_for=parent,
            modal=False,
            default_width=860,
            default_height=640,
            title="Explorar Modpacks",
        )
        self.main_win = parent
        self.manager = manager
        self._search_token = 0

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(root)

        header = Adw.HeaderBar()
        self.source_dd = Gtk.DropDown.new_from_strings(["Modrinth", "CurseForge"])
        self.source_dd.connect("notify::selected", lambda *_: self._do_search())
        header.pack_start(self.source_dd)

        cfg_btn = Gtk.Button.new_from_icon_name("emblem-system-symbolic")
        cfg_btn.set_tooltip_text("Configurar CurseForge API Key")
        cfg_btn.connect("clicked", lambda *_: self.main_win.open_settings())
        header.pack_end(cfg_btn)
        root.append(header)

        # Barra de busca + filtros
        bar = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=8,
            margin_top=12,
            margin_bottom=10,
            margin_start=16,
            margin_end=16,
        )
        self.search_entry = Gtk.SearchEntry(placeholder_text="Buscar modpack (ex: TerraFirmaGreg, All the Mods, Create)…")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("activate", lambda *_: self._do_search())
        bar.append(self.search_entry)

        self.mc_dd = Gtk.DropDown.new_from_strings(["Todas", "1.21.1", "1.20.1", "1.19.2", "1.18.2", "1.16.5"])
        self.mc_dd.set_tooltip_text("Versão")
        self.mc_dd.connect("notify::selected", lambda *_: self._do_search())
        bar.append(self.mc_dd)

        self.loader_dd = Gtk.DropDown.new_from_strings(["Todos", "Forge", "NeoForge", "Fabric", "Quilt"])
        self.loader_dd.set_tooltip_text("Loader")
        self.loader_dd.connect("notify::selected", lambda *_: self._do_search())
        bar.append(self.loader_dd)

        go_btn = Gtk.Button(label="Buscar")
        go_btn.add_css_class("suggested-action")
        go_btn.connect("clicked", lambda *_: self._do_search())
        bar.append(go_btn)

        root.append(bar)

        # Conteúdo
        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        root.append(self.stack)

        loading = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=10,
            valign=Gtk.Align.CENTER,
            halign=Gtk.Align.CENTER,
        )
        sp = Gtk.Spinner(spinning=True)
        sp.set_size_request(34, 34)
        loading.append(sp)
        loading.append(Gtk.Label(label="Buscando modpacks…"))
        self.stack.add_named(loading, "loading")

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        self.results_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=0,
            margin_top=6,
            margin_bottom=16,
            margin_start=16,
            margin_end=16,
        )
        scrolled.set_child(self.results_box)
        self.stack.add_named(scrolled, "results")

        self.msg_lbl = Gtk.Label(wrap=True, margin_start=28, margin_end=28)
        self.stack.add_named(self.msg_lbl, "msg")

        self._do_search()

    def _get_selected_str(self, dd: Gtk.DropDown) -> str:
        item = dd.get_selected_item()
        return item.get_string() if item else ""

    def _do_search(self) -> None:
        self._search_token += 1
        token = self._search_token
        source = self._get_selected_str(self.source_dd)
        query = self.search_entry.get_text()
        mc_ver = self._get_selected_str(self.mc_dd)
        loader = self._get_selected_str(self.loader_dd)

        self.stack.set_visible_child_name("loading")

        def worker() -> None:
            try:
                if source == "Modrinth":
                    res = search_modrinth(query=query, mc_version=mc_ver, loader=loader)
                else:
                    res = search_curseforge(query=query, mc_version=mc_ver, loader=loader)
                GLib.idle_add(self._render_results, token, res)
            except Exception as exc:
                GLib.idle_add(self._show_error, token, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _show_error(self, token: int, text: str) -> None:
        if token != self._search_token:
            return
        self.msg_lbl.set_text(text)
        self.stack.set_visible_child_name("msg")

    def _render_results(self, token: int, results: list[ModpackSearchResult]) -> None:
        if token != self._search_token:
            return
        while child := self.results_box.get_first_child():
            self.results_box.remove(child)

        if not results:
            self._show_error(token, "Nenhum modpack encontrado com esses filtros.")
            return

        for mp in results:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            row.add_css_class("pack-row")

            thumb_box = Gtk.Box()
            thumb_box.add_css_class("thumb-box")
            thumb_box.set_size_request(56, 56)
            thumb_box.set_valign(Gtk.Align.CENTER)
            thumb_box.set_overflow(Gtk.Overflow.HIDDEN)

            pic = Gtk.Picture()
            pic.set_size_request(56, 56)
            pic.set_content_fit(Gtk.ContentFit.COVER)
            thumb_box.append(pic)
            row.append(thumb_box)

            if mp.icon_url:
                self._load_thumb_async(mp.icon_url, pic)

            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            info.set_hexpand(True)

            title = Gtk.Label(label=mp.title, xalign=0)
            title.add_css_class("card-title")
            title.set_ellipsize(3)
            info.append(title)

            desc = Gtk.Label(label=mp.summary or "Sem descrição", xalign=0, wrap=True)
            desc.add_css_class("card-desc")
            desc.set_lines(2)
            desc.set_ellipsize(3)
            info.append(desc)

            meta_parts = []
            if mp.author:
                meta_parts.append(f"por {mp.author}")
            meta_parts.append(f"{format_downloads(mp.downloads)} downloads")
            if mp.loaders:
                meta_parts.append(", ".join(l.title() for l in mp.loaders))
            meta = Gtk.Label(label=" • ".join(meta_parts), xalign=0)
            meta.add_css_class("pack-meta")
            info.append(meta)

            row.append(info)

            btn = Gtk.Button(label="Escolher versão…")
            btn.add_css_class("suggested-action")
            btn.set_valign(Gtk.Align.CENTER)
            btn.connect("clicked", lambda *_, m=mp: self._open_versions(m))
            row.append(btn)

            self.results_box.append(row)

        self.stack.set_visible_child_name("results")

    def _load_thumb_async(self, url: str, pic: Gtk.Picture) -> None:
        def worker() -> None:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=12) as r:
                    raw = r.read()
                tex = build_thumb_texture_from_bytes(raw, size=112)
                if tex:
                    GLib.idle_add(pic.set_paintable, tex)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _open_versions(self, mp: ModpackSearchResult) -> None:
        mc_ver = self._get_selected_str(self.mc_dd)
        loader = self._get_selected_str(self.loader_dd)
        dlg = VersionPickerDialog(self, mp, mc_ver, loader, on_install=self._start_install)
        dlg.present()

    def _start_install(self, mp: ModpackSearchResult, ver: ModpackVersion) -> None:
        prog = InstallProgressDialog(self, f"Instalando {mp.title}")
        prog.present()

        def worker() -> None:
            try:
                report = install_from_remote(
                    mp,
                    ver,
                    self.manager,
                    progress=lambda f, m: GLib.idle_add(prog.update_progress, f, m),
                )
                GLib.idle_add(self._on_install_done, prog, report, None)
            except Exception as exc:
                GLib.idle_add(self._on_install_done, prog, None, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_install_done(
        self,
        prog: InstallProgressDialog,
        report: Optional[InstallReport],
        err: Optional[str],
    ) -> None:
        prog.close()
        if err or report is None:
            self.main_win.show_error("Erro ao instalar modpack", err or "Erro desconhecido.")
            return
        self.main_win.refresh()
        self.main_win.show_install_summary(report)


class InstanceFormDialog(Adw.Window):
    """Janela de criação / edição de instância."""

    def __init__(
        self,
        parent: Gtk.Window,
        on_submit,
        instance: Optional[Instance] = None,
    ) -> None:
        super().__init__(
            transient_for=parent,
            modal=True,
            default_width=460,
            default_height=620,
            resizable=True,
        )
        self.on_submit = on_submit
        self.instance = instance
        self.selected_image: Optional[str] = instance.image if instance else ""
        self.image_changed = False

        is_edit = instance is not None
        self.set_title("Editar Instância" if is_edit else "Nova Instância Limpa")

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(root)

        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        header.set_show_start_title_buttons(False)

        cancel_btn = Gtk.Button(label="Cancelar")
        cancel_btn.connect("clicked", lambda *_: self.close())
        header.pack_start(cancel_btn)

        self.save_btn = Gtk.Button(label="Salvar" if is_edit else "Criar")
        self.save_btn.add_css_class("suggested-action")
        self.save_btn.connect("clicked", self._on_save)
        header.pack_end(self.save_btn)
        root.append(header)

        content = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            margin_top=18,
            margin_bottom=18,
            margin_start=18,
            margin_end=18,
        )
        root.append(content)

        preview_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        preview_frame.add_css_class("preview-box")
        preview_frame.set_size_request(424, 160)
        preview_frame.set_halign(Gtk.Align.CENTER)
        preview_frame.set_overflow(Gtk.Overflow.HIDDEN)

        self.preview_stack = Gtk.Stack()
        self.preview_stack.set_size_request(424, 160)

        self.preview_picture = Gtk.Picture()
        self.preview_picture.set_size_request(424, 160)
        self.preview_picture.set_content_fit(Gtk.ContentFit.COVER)
        self.preview_picture.set_can_shrink(True)
        self.preview_stack.add_named(self.preview_picture, "image")

        placeholder = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=6,
            valign=Gtk.Align.CENTER,
            halign=Gtk.Align.CENTER,
        )
        ph_icon = Gtk.Image.new_from_icon_name("image-x-generic-symbolic")
        ph_icon.set_pixel_size(36)
        ph_icon.set_opacity(0.6)
        ph_lbl = Gtk.Label(label="Sem imagem de capa (opcional)")
        ph_lbl.set_opacity(0.65)
        placeholder.append(ph_icon)
        placeholder.append(ph_lbl)
        self.preview_stack.add_named(placeholder, "empty")

        preview_frame.append(self.preview_stack)
        content.append(preview_frame)

        img_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.END)
        clear_img_btn = Gtk.Button(label="Remover imagem")
        clear_img_btn.connect("clicked", self._on_clear_image)
        choose_img_btn = Gtk.Button(label="Escolher imagem…")
        choose_img_btn.connect("clicked", self._on_choose_image)
        img_btns.append(clear_img_btn)
        img_btns.append(choose_img_btn)
        content.append(img_btns)

        group = Adw.PreferencesGroup()

        self.name_row = Adw.EntryRow(title="Nome da instância")
        if instance:
            self.name_row.set_text(instance.name)
        self.name_row.connect("entry-activated", lambda *_: self._on_save())
        group.add(self.name_row)

        self.desc_row = Adw.EntryRow(title="Descrição (opcional)")
        if instance:
            self.desc_row.set_text(instance.description)
        self.desc_row.connect("entry-activated", lambda *_: self._on_save())
        group.add(self.desc_row)

        self._installed_vers = ["(Nenhuma)"] + list_installed_versions()
        self.ver_row = Adw.ComboRow(title="Versão do jogo")
        self.ver_row.set_model(Gtk.StringList.new(self._installed_vers))
        cur_ver = get_instance_version_id(instance) if instance else ""
        if cur_ver in self._installed_vers:
            self.ver_row.set_selected(self._installed_vers.index(cur_ver))
        group.add(self.ver_row)

        self.ram_row = Adw.SpinRow.new_with_range(2048, 12288, 512)
        self.ram_row.set_title("RAM desta instância (MB)")
        self.ram_row.set_value(get_instance_ram_mb(instance) if instance else int(get_launcher_settings().get("default_ram_mb", 7168)))
        group.add(self.ram_row)

        self.activate_row = None
        if not is_edit:
            self.activate_row = Adw.SwitchRow(
                title="Ativar ao criar",
                subtitle="Define esta nova instância limpa como vigente imediatamente",
            )
            self.activate_row.set_active(False)
            group.add(self.activate_row)

        content.append(group)

        self.error_lbl = Gtk.Label(xalign=0)
        self.error_lbl.add_css_class("error")
        self.error_lbl.set_visible(False)
        content.append(self.error_lbl)

        self._refresh_preview()

    def _refresh_preview(self) -> None:
        tex = build_cover_texture(self.selected_image or "", width=848, height=320)
        if tex is not None:
            self.preview_picture.set_paintable(tex)
            self.preview_stack.set_visible_child_name("image")
        else:
            self.preview_picture.set_paintable(None)
            self.preview_stack.set_visible_child_name("empty")

    def _on_clear_image(self, *_args) -> None:
        self.selected_image = ""
        self.image_changed = True
        self._refresh_preview()

    def _on_choose_image(self, *_args) -> None:
        dialog = Gtk.FileDialog(title="Escolher imagem da instância")
        img_filter = Gtk.FileFilter()
        img_filter.set_name("Imagens (PNG, JPG, WEBP)")
        for pattern in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
            img_filter.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(img_filter)
        dialog.set_filters(filters)
        dialog.set_default_filter(img_filter)
        dialog.open(self, None, self._on_file_chosen)

    def _on_file_chosen(self, dialog: Gtk.FileDialog, result) -> None:
        try:
            gfile = dialog.open_finish(result)
        except Exception:
            return
        if gfile:
            path = gfile.get_path()
            if path:
                self.selected_image = path
                self.image_changed = True
                self._refresh_preview()

    def _on_save(self, *_args) -> None:
        name = self.name_row.get_text().strip()
        desc = self.desc_row.get_text().strip()
        if not name:
            self.error_lbl.set_text("Informe um nome para a instância.")
            self.error_lbl.set_visible(True)
            return

        activate = self.activate_row.get_active() if self.activate_row else False
        img_arg = self.selected_image if (self.instance is None or self.image_changed) else None
        sel_ver = self._installed_vers[self.ver_row.get_selected()]
        ver_arg = "" if sel_ver == "(Nenhuma)" else sel_ver
        ram_arg = int(self.ram_row.get_value())
        try:
            self.on_submit(
                name=name,
                description=desc,
                image=img_arg,
                activate=activate,
                version_id=ver_arg,
                ram_mb=ram_arg,
            )
        except Exception as exc:
            self.error_lbl.set_text(str(exc))
            self.error_lbl.set_visible(True)
            return
        self.close()


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, manager: InstanceManager) -> None:
        super().__init__(application=app, title="Instances", default_width=1040, default_height=680)
        self.manager = manager

        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        self.root_stack = Gtk.Stack()
        self.root_stack.set_vexpand(True)
        self.root_stack.set_hexpand(True)
        self.toast_overlay.set_child(self.root_stack)

        # 1. Tela de entrada (splash animado)
        splash_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=14,
            valign=Gtk.Align.FILL,
            halign=Gtk.Align.FILL,
        )
        splash_box.add_css_class("splash-bg")

        self.splash_inner = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            valign=Gtk.Align.CENTER,
            halign=Gtk.Align.CENTER,
            vexpand=True,
            hexpand=True,
        )
        self.splash_inner.set_opacity(0.0)

        icon_svg = Path(__file__).resolve().parent / "icon.svg"
        if not icon_svg.is_file():
            icon_svg = Path("/usr/share/icons/hicolor/scalable/apps/instances.svg")
        if icon_svg.is_file():
            logo = Gtk.Picture.new_for_filename(str(icon_svg))
            logo.set_size_request(92, 92)
            logo.set_halign(Gtk.Align.CENTER)
            self.splash_inner.append(logo)

        sp_title = Gtk.Label(label="Instances")
        sp_title.add_css_class("splash-title")
        self.splash_inner.append(sp_title)

        sp_sub = Gtk.Label(label="Launcher & Gerenciador de Instâncias")
        sp_sub.add_css_class("splash-sub")
        self.splash_inner.append(sp_sub)

        self.splash_bar = Gtk.ProgressBar()
        self.splash_bar.add_css_class("splash-bar")
        self.splash_bar.set_halign(Gtk.Align.CENTER)
        self.splash_bar.set_margin_top(6)
        self.splash_bar.set_fraction(0.0)
        self.splash_inner.append(self.splash_bar)

        splash_box.append(self.splash_inner)
        self.root_stack.add_named(splash_box, "splash")

        # 2. Conteúdo principal
        self.main_outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.main_outer.set_opacity(0.0)
        self.root_stack.add_named(self.main_outer, "main")
        outer = self.main_outer

        # HeaderBar
        header = Adw.HeaderBar()
        self.title_widget = Adw.WindowTitle(title="Instances", subtitle="")
        header.set_title_widget(self.title_widget)

        new_btn = Gtk.Button()
        new_btn.add_css_class("suggested-action")
        new_btn_box = Gtk.Box(spacing=6)
        new_btn_box.append(Gtk.Image.new_from_icon_name("list-add-symbolic"))
        new_btn_box.append(Gtk.Label(label="Nova"))
        new_btn.set_child(new_btn_box)
        new_btn.set_tooltip_text("Criar nova instância limpa")
        new_btn.connect("clicked", self._on_new_instance)
        header.pack_start(new_btn)

        explore_btn = Gtk.Button()
        explore_box = Gtk.Box(spacing=6)
        explore_box.append(Gtk.Image.new_from_icon_name("system-search-symbolic"))
        explore_box.append(Gtk.Label(label="Explorar"))
        explore_btn.set_child(explore_box)
        explore_btn.set_tooltip_text("Buscar e instalar modpacks (Modrinth / CurseForge)")
        explore_btn.connect("clicked", self._on_explore_modpacks)
        header.pack_start(explore_btn)

        import_btn = Gtk.Button.new_from_icon_name("document-open-symbolic")
        import_btn.set_tooltip_text("Importar arquivo .mrpack ou .zip")
        import_btn.connect("clicked", self._on_import_archive)
        header.pack_start(import_btn)

        versions_btn = Gtk.Button()
        versions_box = Gtk.Box(spacing=6)
        versions_box.append(Gtk.Image.new_from_icon_name("software-update-available-symbolic"))
        versions_box.append(Gtk.Label(label="Versões"))
        versions_btn.set_child(versions_box)
        versions_btn.set_tooltip_text("Instalar versões Vanilla, Forge, NeoForge, Fabric ou Quilt")
        versions_btn.connect("clicked", self._on_open_versions)
        header.pack_end(versions_btn)

        sync_btn = Gtk.Button.new_from_icon_name("emblem-synchronizing-symbolic")
        sync_btn.set_tooltip_text("Sincronizar arquivos da instância vigente")
        sync_btn.connect("clicked", self._on_sync_active)
        header.pack_end(sync_btn)

        cfg_btn = Gtk.Button.new_from_icon_name("emblem-system-symbolic")
        cfg_btn.set_tooltip_text("Configurações (CurseForge API Key)")
        cfg_btn.connect("clicked", lambda *_: self.open_settings())
        header.pack_end(cfg_btn)

        refresh_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        refresh_btn.set_tooltip_text("Atualizar lista")
        refresh_btn.connect("clicked", lambda *_: self.refresh())
        header.pack_end(refresh_btn)

        outer.append(header)

        # Área principal com scroll + Clamp centralizado
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_hexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        outer.append(scrolled)

        clamp = Adw.Clamp(maximum_size=1320, tightening_threshold=980)
        scrolled.set_child(clamp)

        body = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=16,
            margin_top=22,
            margin_bottom=28,
            margin_start=24,
            margin_end=24,
        )
        clamp.set_child(body)

        self.section_lbl = Gtk.Label(xalign=0)
        self.section_lbl.add_css_class("section-header")
        body.append(self.section_lbl)

        self.flow = Gtk.FlowBox()
        self.flow.set_valign(Gtk.Align.START)
        self.flow.set_halign(Gtk.Align.FILL)
        self.flow.set_hexpand(True)
        self.flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flow.set_homogeneous(False)
        self.flow.set_column_spacing(20)
        self.flow.set_row_spacing(20)
        self.flow.set_min_children_per_line(1)
        self.flow.set_max_children_per_line(4)
        body.append(self.flow)

        # Rodapé discreto com verificador de update, versão e link do GitHub (CONTRIBUTING.md)
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("footer-bar")

        self.update_btn = Gtk.Button()
        self.update_btn.add_css_class("update-pill")
        self.update_btn.set_visible(False)
        self.update_btn.set_valign(Gtk.Align.CENTER)
        footer.append(self.update_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        footer.append(spacer)

        ver_lbl = Gtk.Label(label=f"Instances v{APP_VERSION}")
        ver_lbl.add_css_class("footer-text")
        ver_lbl.set_valign(Gtk.Align.CENTER)
        footer.append(ver_lbl)

        gh_footer_btn = Gtk.Button()
        gh_footer_btn.add_css_class("flat")
        gh_footer_btn.set_tooltip_text("Contribuir no GitHub (CONTRIBUTING.md)")
        gh_footer_box = Gtk.Box(spacing=5)
        gh_footer_box.append(make_github_icon(15))
        gh_footer_lbl = Gtk.Label(label="GitHub")
        gh_footer_lbl.add_css_class("footer-text")
        gh_footer_box.append(gh_footer_lbl)
        gh_footer_btn.set_child(gh_footer_box)
        gh_footer_btn.connect("clicked", lambda *_: open_url(GITHUB_CONTRIBUTING_URL))
        footer.append(gh_footer_btn)

        outer.append(footer)

        self.refresh()
        self.root_stack.set_visible_child_name("splash")
        self._start_entrance_animation()
        self._check_app_updates_async()

    def _check_app_updates_async(self) -> None:
        def worker() -> None:
            res = check_latest_release()
            if res:
                tag, url = res
                GLib.idle_add(self._show_update_pill, tag, url)

        threading.Thread(target=worker, daemon=True).start()

    def _show_update_pill(self, tag: str, url: str) -> None:
        self.update_btn.set_label(f"Nova versão {tag} disponível")
        self.update_btn.set_tooltip_text(f"Abrir release {tag} no GitHub")
        self.update_btn.connect("clicked", lambda *_: open_url(url))
        self.update_btn.set_visible(True)

    def _start_entrance_animation(self) -> None:
        """Animação suave de entrada (60 FPS, funciona mesmo com animações do GNOME desligadas)."""
        state = {"step": 0}
        fade_in_steps = 16   # ~260 ms
        hold_steps = 20      # ~320 ms
        fade_out_steps = 12  # ~190 ms
        main_in_steps = 16   # ~260 ms

        def tick() -> bool:
            s = state["step"]
            state["step"] = s + 1

            if s <= fade_in_steps:
                t = s / fade_in_steps
                eased = 1.0 - (1.0 - t) ** 3
                self.splash_inner.set_opacity(eased)
                self.splash_bar.set_fraction(0.35 * eased)
                return True

            s2 = s - fade_in_steps
            if s2 <= hold_steps:
                t = s2 / hold_steps
                self.splash_bar.set_fraction(0.35 + 0.65 * t)
                return True

            s3 = s2 - hold_steps
            if s3 <= fade_out_steps:
                t = s3 / fade_out_steps
                self.splash_inner.set_opacity(max(0.0, 1.0 - t))
                return True

            if s3 == fade_out_steps + 1:
                self.root_stack.set_visible_child_name("main")
                self.main_outer.set_opacity(0.0)
                return True

            s4 = s3 - fade_out_steps - 1
            if s4 <= main_in_steps:
                t = s4 / main_in_steps
                eased = 1.0 - (1.0 - t) ** 3
                self.main_outer.set_opacity(eased)
                return True

            self.main_outer.set_opacity(1.0)
            return False

        GLib.timeout_add(16, tick)

    def show_toast(self, message: str) -> None:
        self.toast_overlay.add_toast(Adw.Toast.new(message))

    def show_error(self, title: str, message: str) -> None:
        dlg = Adw.MessageDialog(transient_for=self, heading=title, body=message)
        dlg.add_response("ok", "OK")
        dlg.set_default_response("ok")
        dlg.present()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self, on_saved=lambda: self.show_toast("Configurações salvas."))
        dlg.present()

    def show_install_summary(self, report: InstallReport) -> None:
        lines = [
            f"Instância '{report.instance.name}' criada com sucesso!",
            f"• Mods instalados: {report.mods_downloaded}",
            f"• Arquivos extras/configs: {report.overrides_extracted}",
        ]
        if report.mc_version or report.loader_info:
            req = " + ".join(x for x in (report.mc_version, report.loader_info) if x)
            lines.append(f"• No Legacy, selecione: {req}")
        if report.manual_downloads:
            lines.append(
                f"\nAtenção: {len(report.manual_downloads)} item(ns) não puderam ser baixados automaticamente "
                "(bloqueio do autor no CurseForge ou API Key ausente)."
            )
            for fname, url in report.manual_downloads[:6]:
                lines.append(f"  - {fname}: {url}")

        dlg = Adw.MessageDialog(
            transient_for=self,
            heading="Modpack instalado",
            body="\n".join(lines),
        )
        dlg.add_response("ok", "OK")
        dlg.add_response("activate", "Ativar agora")
        dlg.set_response_appearance("activate", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("ok")

        def on_resp(_d, resp: str) -> None:
            if resp == "activate":
                self._on_activate(report.instance)

        dlg.connect("response", on_resp)
        dlg.present()

    def refresh(self) -> None:
        while child := self.flow.get_first_child():
            self.flow.remove(child)

        active_id = self.manager.get_active_id()
        instances = self.manager.list_instances()

        instances.sort(key=lambda i: (0 if i.id == active_id else 1, i.name.lower()))
        self.title_widget.set_subtitle("")

        self.section_lbl.set_text(f"SUAS INSTÂNCIAS ({len(instances)})")

        for inst in instances:
            card = self._build_card(inst, is_active=(inst.id == active_id))
            fb_child = Gtk.FlowBoxChild()
            fb_child.set_halign(Gtk.Align.START)
            fb_child.set_valign(Gtk.Align.START)
            fb_child.set_child(card)
            self.flow.append(fb_child)

    def _build_card(self, inst: Instance, is_active: bool) -> Gtk.Widget:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.set_size_request(CARD_WIDTH, -1)
        card.set_hexpand(False)
        card.set_vexpand(False)
        card.set_halign(Gtk.Align.START)
        card.add_css_class("instance-card")
        if is_active:
            card.add_css_class("instance-card-active")
        card.set_overflow(Gtk.Overflow.HIDDEN)

        overlay = Gtk.Overlay()
        overlay.set_size_request(COVER_W, COVER_H)

        cover_box = Gtk.Box()
        cover_box.add_css_class("cover-container")
        cover_box.set_size_request(COVER_W, COVER_H)
        cover_box.set_overflow(Gtk.Overflow.HIDDEN)

        tex = build_cover_texture(inst.image, width=COVER_W * 2, height=COVER_H * 2)
        if tex is not None:
            pic = Gtk.Picture.new_for_paintable(tex)
            pic.set_size_request(COVER_W, COVER_H)
            pic.set_content_fit(Gtk.ContentFit.COVER)
            pic.set_can_shrink(True)
            cover_box.append(pic)
        else:
            ph = Gtk.Image.new_from_icon_name("folder-symbolic")
            ph.set_pixel_size(48)
            ph.set_opacity(0.42)
            ph.set_hexpand(True)
            ph.set_vexpand(True)
            cover_box.append(ph)

        overlay.set_child(cover_box)

        scrim = Gtk.Box()
        scrim.add_css_class("cover-scrim")
        scrim.set_hexpand(True)
        scrim.set_vexpand(True)
        overlay.add_overlay(scrim)

        if is_active:
            badge = Gtk.Label(label="● VIGENTE")
            badge.add_css_class("badge-active")
            badge.set_halign(Gtk.Align.START)
            badge.set_valign(Gtk.Align.START)
            badge.set_margin_top(10)
            badge.set_margin_start(10)
            overlay.add_overlay(badge)

        mod_count = self.manager.count_mods(inst)
        mods_lbl = Gtk.Label(label=f"{mod_count} mod" if mod_count == 1 else f"{mod_count} mods")
        mods_lbl.add_css_class("badge-mods")
        mods_lbl.set_halign(Gtk.Align.END)
        mods_lbl.set_valign(Gtk.Align.START)
        mods_lbl.set_margin_top(10)
        mods_lbl.set_margin_end(10)
        overlay.add_overlay(mods_lbl)

        saved_ver = (inst.legacy_profile or {}).get("login.version", "")
        if saved_ver:
            ver_pill = Gtk.Label(label=saved_ver)
            ver_pill.add_css_class("badge-mods")
            ver_pill.set_halign(Gtk.Align.START)
            ver_pill.set_valign(Gtk.Align.END)
            ver_pill.set_margin_bottom(10)
            ver_pill.set_margin_start(10)
            overlay.add_overlay(ver_pill)

        card.append(overlay)

        inner = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=6,
            margin_top=14,
            margin_bottom=14,
            margin_start=15,
            margin_end=15,
        )
        inner.set_vexpand(True)

        title_lbl = Gtk.Label(label=inst.name, xalign=0)
        title_lbl.add_css_class("card-title")
        title_lbl.set_ellipsize(3)
        title_lbl.set_max_width_chars(26)
        inner.append(title_lbl)

        desc_text = inst.description or "Instância limpa pronta para instalar pacotes."
        desc_lbl = Gtk.Label(label=desc_text, xalign=0, wrap=True)
        desc_lbl.add_css_class("card-desc")
        desc_lbl.set_lines(2)
        desc_lbl.set_ellipsize(3)
        desc_lbl.set_max_width_chars(34)
        desc_lbl.set_size_request(-1, 36)
        desc_lbl.set_valign(Gtk.Align.START)
        desc_lbl.set_vexpand(True)
        inner.append(desc_lbl)

        # Tempo de jogo e última sessão
        pt = format_playtime(inst.playtime_seconds)
        lp = format_last_played(inst.last_played_at)
        if pt and lp:
            play_txt = f"Jogado: {pt} • {lp}"
        elif pt:
            play_txt = f"Jogado: {pt}"
        elif lp:
            play_txt = f"Última vez: {lp}"
        else:
            play_txt = "Ainda não jogado"
        play_lbl = Gtk.Label(label=play_txt, xalign=0)
        play_lbl.add_css_class("playtime-meta")
        inner.append(play_lbl)

        btn_row = Gtk.Box(spacing=6, margin_top=10)

        play_btn = Gtk.Button()
        play_box = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        play_box.append(Gtk.Image.new_from_icon_name("media-playback-start-symbolic"))
        play_box.append(Gtk.Label(label="Jogar"))
        play_btn.set_child(play_box)
        play_btn.add_css_class("suggested-action")
        play_btn.add_css_class("card-btn")
        play_btn.set_hexpand(True)
        play_btn.set_tooltip_text("Ativar e iniciar esta instância diretamente")
        play_btn.connect("clicked", lambda *_, i=inst: self._on_play_instance(i))
        btn_row.append(play_btn)

        mods_btn = Gtk.Button.new_from_icon_name("application-x-addon-symbolic")
        mods_btn.add_css_class("card-btn")
        mods_btn.set_tooltip_text("Gerenciar mods desta instância")
        mods_btn.connect("clicked", lambda *_, i=inst: self._on_open_mods_manager(i))
        btn_row.append(mods_btn)

        # Menu 'Mais opções' (mantém o card limpo e com largura exata)
        more_btn = Gtk.MenuButton(icon_name="view-more-symbolic")
        more_btn.add_css_class("card-btn")
        more_btn.set_tooltip_text("Mais opções")

        popover = Gtk.Popover()
        pop_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=4,
            margin_top=6,
            margin_bottom=6,
            margin_start=6,
            margin_end=6,
        )

        def add_menu_item(icon: str, label: str, cb, *, sensitive: bool = True, destructive: bool = False) -> None:
            b = Gtk.Button()
            b.add_css_class("flat")
            b.add_css_class("popover-menu-btn")
            if destructive:
                b.add_css_class("destructive-action")
            b.set_sensitive(sensitive)
            hb = Gtk.Box(spacing=8)
            hb.append(Gtk.Image.new_from_icon_name(icon))
            hb.append(Gtk.Label(label=label, xalign=0))
            b.set_child(hb)
            if sensitive:
                b.connect("clicked", lambda *_: (popover.popdown(), cb()))
            pop_box.append(b)

        add_menu_item(
            "emblem-default-symbolic",
            "Já é a vigente" if is_active else "Definir como vigente",
            lambda i=inst: self._on_activate(i),
            sensitive=not is_active,
        )
        add_menu_item("folder-open-symbolic", "Abrir pasta", lambda i=inst: self._on_open_folder(i))
        add_menu_item("edit-copy-symbolic", "Duplicar instância…", lambda i=inst: self._on_clone_instance(i))
        add_menu_item("document-save-symbolic", "Exportar (.zip)…", lambda i=inst: self._on_export_instance(i))
        add_menu_item("document-edit-symbolic", "Editar instância", lambda i=inst: self._on_edit_instance(i))
        pop_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        add_menu_item(
            "user-trash-symbolic",
            "Excluir instância",
            lambda i=inst: self._on_delete_instance(i),
            sensitive=not is_active,
            destructive=not is_active,
        )

        popover.set_child(pop_box)
        more_btn.set_popover(popover)
        btn_row.append(more_btn)

        inner.append(btn_row)
        card.append(inner)
        return card

    def _on_new_instance(self, *_args) -> None:
        def handle(
            name: str,
            description: str,
            image: Optional[str],
            activate: bool,
            version_id: str = "",
            ram_mb: int = 7168,
        ) -> None:
            inst = self.manager.create_instance(
                name=name,
                description=description,
                image_path=image or "",
                activate=activate,
            )
            save_instance_launch_config(self.manager, inst.id, version_id=version_id, ram_mb=ram_mb)
            self.refresh()
            if activate:
                self.show_toast(f"Instância '{inst.name}' criada e definida como vigente!")
            else:
                self.show_toast(f"Instância limpa '{inst.name}' criada!")

        dlg = InstanceFormDialog(self, on_submit=handle)
        dlg.present()

    def _on_explore_modpacks(self, *_args) -> None:
        win = ModpackExplorerWindow(self, self.manager)
        win.present()

    def _on_import_archive(self, *_args) -> None:
        dialog = Gtk.FileDialog(title="Importar pacote (.mrpack ou .zip)")
        flt = Gtk.FileFilter()
        flt.set_name("Modpacks (.mrpack, .zip)")
        flt.add_pattern("*.mrpack")
        flt.add_pattern("*.zip")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dialog.set_filters(filters)
        dialog.set_default_filter(flt)
        dialog.open(self, None, self._on_archive_chosen)

    def _on_archive_chosen(self, dialog: Gtk.FileDialog, result) -> None:
        try:
            gfile = dialog.open_finish(result)
        except Exception:
            return
        if not gfile:
            return
        path = gfile.get_path()
        if not path:
            return
        archive = Path(path)
        prog = InstallProgressDialog(self, f"Importando {archive.name}")
        prog.present()

        def worker() -> None:
            try:
                report = install_local_archive(
                    archive,
                    self.manager,
                    progress=lambda f, m: GLib.idle_add(prog.update_progress, f, m),
                )
                GLib.idle_add(self._on_import_done, prog, report, None)
            except Exception as exc:
                GLib.idle_add(self._on_import_done, prog, None, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_import_done(
        self,
        prog: InstallProgressDialog,
        report: Optional[InstallReport],
        err: Optional[str],
    ) -> None:
        prog.close()
        if err or report is None:
            self.show_error("Erro ao importar arquivo", err or "Erro desconhecido.")
            return
        self.refresh()
        self.show_install_summary(report)

    def _on_edit_instance(self, inst: Instance) -> None:
        def handle(
            name: str,
            description: str,
            image: Optional[str],
            activate: bool,
            version_id: str = "",
            ram_mb: int = 7168,
        ) -> None:
            self.manager.update_instance(
                instance_id=inst.id,
                name=name,
                description=description,
                image_path=image,
            )
            save_instance_launch_config(self.manager, inst.id, version_id=version_id, ram_mb=ram_mb)
            self.refresh()
            self.show_toast(f"Instância '{name}' atualizada.")

        dlg = InstanceFormDialog(self, on_submit=handle, instance=inst)
        dlg.present()

    def _on_open_versions(self, *_args) -> None:
        dlg = VersionManagerDialog(self)
        dlg.present()

    def _on_play_instance(self, inst: Instance) -> None:
        ver = get_instance_version_id(inst)
        ram = get_instance_ram_mb(inst)
        try:
            proc, _cmd, _java = launch_instance(self.manager, inst, version_id=ver, ram_mb=ram)
        except Exception as exc:
            self.show_error("Não foi possível iniciar o jogo", str(exc))
            return
        self.refresh()
        self.show_toast(f"Iniciando '{inst.name}' ({ver})…")
        console = GameConsoleWindow(self, self.manager, inst, ver, ram, proc)
        console.present()

    def _on_clone_instance(self, inst: Instance) -> None:
        dlg = Adw.Window(
            transient_for=self,
            modal=True,
            default_width=420,
            default_height=200,
            resizable=False,
            title=f"Duplicar — {inst.name}",
        )
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        dlg.set_content(root)

        hdr = Adw.HeaderBar()
        hdr.set_show_start_title_buttons(False)
        hdr.set_show_end_title_buttons(False)
        cancel_btn = Gtk.Button(label="Cancelar")
        cancel_btn.connect("clicked", lambda *_: dlg.close())
        hdr.pack_start(cancel_btn)

        ok_btn = Gtk.Button(label="Duplicar")
        ok_btn.add_css_class("suggested-action")
        hdr.pack_end(ok_btn)
        root.append(hdr)

        body = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=12,
            margin_top=18,
            margin_bottom=18,
            margin_start=18,
            margin_end=18,
        )
        group = Adw.PreferencesGroup(
            description="Copia mods, configs, saves, capa, versão e RAM sem duplicar assets/libraries compartilhados."
        )
        name_row = Adw.EntryRow(title="Nome da nova cópia")
        name_row.set_text(f"{inst.name} (Cópia)")
        group.add(name_row)
        body.append(group)
        root.append(body)

        def start_clone(*_a) -> None:
            new_name = name_row.get_text().strip()
            if not new_name:
                return
            dlg.close()
            prog = InstallProgressDialog(self, f"Duplicando {inst.name}")
            prog.present()

            def worker() -> None:
                try:
                    cloned = self.manager.clone_instance(
                        inst.id,
                        new_name,
                        progress=lambda f, m: GLib.idle_add(prog.update_progress, f, m),
                    )
                    GLib.idle_add(self._on_clone_done, prog, cloned, None)
                except Exception as exc:
                    GLib.idle_add(self._on_clone_done, prog, None, str(exc))

            threading.Thread(target=worker, daemon=True).start()

        ok_btn.connect("clicked", start_clone)
        name_row.connect("entry-activated", start_clone)
        dlg.present()

    def _on_clone_done(self, prog: InstallProgressDialog, cloned: Optional[Instance], err: Optional[str]) -> None:
        prog.close()
        if err or cloned is None:
            self.show_error("Erro ao duplicar instância", err or "Erro desconhecido.")
            return
        self.refresh()
        self.show_toast(f"Instância '{cloned.name}' duplicada com sucesso!")

    def _on_activate(self, inst: Instance) -> None:
        try:
            self.manager.set_active_instance(inst.id)
        except Exception as exc:
            self.show_error("Não foi possível trocar a instância", str(exc))
            return
        self.refresh()
        self.show_toast(f"Instância vigente alterada para '{inst.name}'!")

    def _on_open_mods_manager(self, inst: Instance) -> None:
        win = ModManagerWindow(self, inst)
        win.present()

    def _on_export_instance(self, inst: Instance) -> None:
        dlg = ExportInstanceDialog(self, inst)
        dlg.present()

    def _on_open_folder(self, inst: Instance) -> None:
        subprocess.Popen(["xdg-open", str(inst.path)])

    def _on_delete_instance(self, inst: Instance) -> None:
        dlg = Adw.MessageDialog(
            transient_for=self,
            heading=f"Excluir '{inst.name}'?",
            body=(
                "Todos os mods, configs e mundos (saves) dentro desta instância serão removidos "
                "permanentemente. Os arquivos compartilhados (versions/assets/libraries) não são afetados."
            ),
        )
        dlg.add_response("cancel", "Cancelar")
        dlg.add_response("delete", "Excluir")
        dlg.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("cancel")

        def on_resp(_d, resp: str) -> None:
            if resp != "delete":
                return
            try:
                self.manager.delete_instance(inst.id)
            except Exception as exc:
                self.show_error("Erro ao excluir", str(exc))
                return
            self.refresh()
            self.show_toast(f"Instância '{inst.name}' excluída.")

        dlg.connect("response", on_resp)
        dlg.present()

    def _on_sync_active(self, *_args) -> None:
        try:
            res = self.manager.sync_active_instance()
        except Exception as exc:
            self.show_error("Erro ao sincronizar instância", str(exc))
            return
        self.refresh()
        ver = (res["legacy_profile"] or {}).get("login.version", "")
        xmx = (res["legacy_profile"] or {}).get("minecraft.xmx", "")
        details = []
        if ver:
            details.append(ver)
        if xmx:
            details.append(f"RAM: {xmx}")
        if res["merged_items"]:
            details.append(f"{res['merged_items']} item(ns) consolidado(s)")
        extra = f" ({' • '.join(details)})" if details else ""
        self.show_toast(f"'{res['instance_name']}' salva e sincronizada!{extra}")

    def _on_launch_legacy(self, *_args) -> None:
        wrapper = Path.home() / "Applications" / "mc-instances" / "launch-legacy.sh"
        if wrapper.exists():
            subprocess.Popen([str(wrapper)])
            self.show_toast("Abrindo Legacy…")
        elif Path("/usr/bin/legacylauncher").exists():
            subprocess.Popen(["/usr/bin/legacylauncher"])
            self.show_toast("Abrindo Legacy…")
        else:
            self.show_error("Legacy não encontrado", "Esperado em /usr/bin/legacylauncher.")


class InstancesApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.manager = InstanceManager()

    def do_activate(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        win = self.props.active_window
        if not win:
            win = MainWindow(self, self.manager)
        win.present()


def main() -> int:
    app = InstancesApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
