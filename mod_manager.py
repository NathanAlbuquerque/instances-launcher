#!/usr/bin/env python3
"""Leitor e gerenciador de mods (.jar / .jar.disabled) para cada instância."""

from __future__ import annotations

import json
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class ModEntry:
    path: Path
    filename: str
    enabled: bool
    size_bytes: int
    mod_id: str
    name: str
    version: str
    description: str
    loader: str
    icon_bytes: Optional[bytes] = None


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _parse_toml_mods(toml_text: str) -> tuple[str, str, str, str, str]:
    """Extrai modId, displayName, version, description e logoFile de mods.toml/neoforge.mods.toml."""
    mod_id = ""
    name = ""
    version = ""
    desc = ""
    logo = ""

    # Tenta isolar o primeiro bloco [[mods]]
    m_block = re.search(r"\[\[mods\]\](.*?)(?:\[\[|\Z)", toml_text, flags=re.S)
    section = m_block.group(1) if m_block else toml_text

    def get_str(key: str) -> str:
        # Triple-quoted multiline string
        m3 = re.search(rf'^\s*{key}\s*=\s*"""(.*?)"""', section, flags=re.M | re.S)
        if m3:
            return m3.group(1).strip()
        m3s = re.search(rf"^\s*{key}\s*=\s*'''(.*?)'''", section, flags=re.M | re.S)
        if m3s:
            return m3s.group(1).strip()
        # Single-line quoted string
        m1 = re.search(rf'^\s*{key}\s*=\s*"([^"]*)"', section, flags=re.M)
        if m1:
            return m1.group(1).strip()
        m1s = re.search(rf"^\s*{key}\s*=\s*'([^']*)'", section, flags=re.M)
        if m1s:
            return m1s.group(1).strip()
        return ""

    mod_id = get_str("modId")
    name = get_str("displayName")
    version = get_str("version")
    desc = get_str("description")
    logo = get_str("logoFile")
    return mod_id, name, version, desc, logo


def _read_manifest_version(zf: zipfile.ZipFile) -> str:
    try:
        raw = zf.read("META-INF/MANIFEST.MF").decode("utf-8", errors="ignore")
        for line in raw.splitlines():
            if line.lower().startswith("implementation-version:"):
                return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return ""


def _read_icon_bytes(zf: zipfile.ZipFile, names: set[str], logo_path: str) -> Optional[bytes]:
    if not logo_path:
        return None
    cand = logo_path.lstrip("/")
    if cand in names:
        try:
            data = zf.read(cand)
            if len(data) <= 512 * 1024:
                return data
        except Exception:
            pass
    return None


def inspect_mod_jar(jar_path: Path) -> ModEntry:
    fname = jar_path.name
    enabled = not fname.endswith(".disabled")
    size_bytes = jar_path.stat().st_size if jar_path.exists() else 0

    mod_id = ""
    name = ""
    version = ""
    description = ""
    loader = "Jar"
    icon_bytes = None

    try:
        with zipfile.ZipFile(jar_path, "r") as zf:
            names = set(zf.namelist())
            if "META-INF/neoforge.mods.toml" in names:
                loader = "NeoForge"
                txt = zf.read("META-INF/neoforge.mods.toml").decode("utf-8", errors="ignore")
                mod_id, name, version, description, logo = _parse_toml_mods(txt)
                icon_bytes = _read_icon_bytes(zf, names, logo)
            elif "META-INF/mods.toml" in names:
                loader = "Forge"
                txt = zf.read("META-INF/mods.toml").decode("utf-8", errors="ignore")
                mod_id, name, version, description, logo = _parse_toml_mods(txt)
                icon_bytes = _read_icon_bytes(zf, names, logo)
            elif "fabric.mod.json" in names:
                loader = "Fabric"
                data = json.loads(zf.read("fabric.mod.json").decode("utf-8", errors="ignore"))
                mod_id = str(data.get("id") or "")
                name = str(data.get("name") or "")
                version = str(data.get("version") or "")
                description = str(data.get("description") or "")
                icon_field = data.get("icon")
                if isinstance(icon_field, str):
                    icon_bytes = _read_icon_bytes(zf, names, icon_field)

            if version in ("", "${file.jarVersion}", "${version}", "${mod_version}"):
                version = _read_manifest_version(zf) or ""
    except Exception:
        pass

    clean_stem = fname[:-9] if fname.endswith(".disabled") else fname
    if clean_stem.endswith(".jar"):
        clean_stem = clean_stem[:-4]

    return ModEntry(
        path=jar_path,
        filename=fname,
        enabled=enabled,
        size_bytes=size_bytes,
        mod_id=mod_id or clean_stem.lower(),
        name=_clean_text(name) or clean_stem,
        version=_clean_text(version),
        description=_clean_text(description),
        loader=loader,
        icon_bytes=icon_bytes,
    )


def list_instance_mods(instance_path: Path) -> list[ModEntry]:
    mods_dir = instance_path / "mods"
    if not mods_dir.is_dir():
        return []
    entries: list[ModEntry] = []
    for p in mods_dir.iterdir():
        if not p.is_file():
            continue
        low = p.name.lower()
        if low.endswith(".jar") or low.endswith(".jar.disabled"):
            entries.append(inspect_mod_jar(p))
    entries.sort(key=lambda m: (0 if m.enabled else 1, m.name.lower()))
    return entries


def toggle_mod(entry: ModEntry, enable: bool) -> ModEntry:
    """Ativa ou desativa um mod renomeando .jar <-> .jar.disabled."""
    src = entry.path
    if enable:
        if not src.name.endswith(".disabled"):
            return entry
        dst = src.with_name(src.name[:-9])
    else:
        if src.name.endswith(".disabled"):
            return entry
        dst = src.with_name(src.name + ".disabled")

    if dst.exists():
        raise FileExistsError(f"Já existe um arquivo com o nome {dst.name}.")
    src.rename(dst)
    entry.path = dst
    entry.filename = dst.name
    entry.enabled = enable
    return entry


def delete_mod(entry: ModEntry) -> None:
    if entry.path.exists():
        entry.path.unlink()


def add_mod_files(instance_path: Path, src_paths: list[Path]) -> int:
    mods_dir = instance_path / "mods"
    mods_dir.mkdir(parents=True, exist_ok=True)
    added = 0
    for src in src_paths:
        if src.is_file() and src.suffix.lower() == ".jar":
            shutil.copy2(src, mods_dir / src.name)
            added += 1
    return added
