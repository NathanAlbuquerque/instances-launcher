#!/usr/bin/env python3
"""Backend de gerenciamento de instâncias do Minecraft para o Legacy Launcher."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass, asdict, field
from datetime import datetime
from pathlib import Path
from typing import Optional

HOME = Path.home()
MC_SYMLINK = HOME / ".minecraft"
SHARED_DIR = HOME / ".minecraft-shared"
INSTANCES_ROOT = HOME / "Documents" / "mods" / "instances"
COVERS_DIR = INSTANCES_ROOT / "_covers"
REGISTRY_FILE = INSTANCES_ROOT / "instances.json"
LEGACY_PROPS = HOME / ".tlauncher" / "legacy.properties"
SHARED_SUBDIRS = ("assets", "libraries", "versions")
CLEAN_SUBDIRS = ("mods", "config", "saves", "resourcepacks", "shaderpacks")


LEGACY_PROFILE_KEYS = (
    "login.version",
    "minecraft.xmx",
    "minecraft.gpu",
    "minecraft.fullscreen",
    "minecraft.size",
    "minecraft.improvedargs",
)


@dataclass
class Instance:
    id: str
    name: str
    description: str = ""
    image: str = ""
    created_at: str = ""
    last_synced_at: str = ""
    legacy_profile: dict = field(default_factory=dict)
    playtime_seconds: int = 0
    last_played_at: str = ""

    @property
    def path(self) -> Path:
        return INSTANCES_ROOT / self.id


def slugify(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", norm).strip("-").lower()
    return slug or "instancia"


def is_minecraft_running() -> tuple[bool, str]:
    """Verifica se o Legacy Launcher ou Minecraft está rodando."""
    try:
        out = subprocess.check_output(["ps", "-eo", "pid,args"], text=True)
    except Exception:
        return False, ""
    my_pid = str(os.getpid())
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2:
            continue
        pid, cmd = parts
        if pid == my_pid:
            continue
        low = cmd.lower()
        if "legacylauncher" in low or "net.minecraft.client.main.main" in low or "cpw.mods.bootstraplauncher" in low:
            return True, cmd
    return False, ""


class InstanceManager:
    def __init__(self) -> None:
        INSTANCES_ROOT.mkdir(parents=True, exist_ok=True)
        COVERS_DIR.mkdir(parents=True, exist_ok=True)
        SHARED_DIR.mkdir(parents=True, exist_ok=True)
        for sub in SHARED_SUBDIRS:
            (SHARED_DIR / sub).mkdir(parents=True, exist_ok=True)
        if not REGISTRY_FILE.exists():
            self._bootstrap_first_run()

    def _bootstrap_first_run(self) -> None:
        """Migra automaticamente ~/.minecraft existente na primeira execução em um PC novo."""
        default_id = "principal"
        default_dir = INSTANCES_ROOT / default_id
        cover_path = ""

        if MC_SYMLINK.is_dir() and not MC_SYMLINK.is_symlink() and not default_dir.exists():
            running, _ = is_minecraft_running()
            if not running:
                for sub in SHARED_SUBDIRS:
                    src = MC_SYMLINK / sub
                    dst = SHARED_DIR / sub
                    if src.exists() and not dst.exists():
                        shutil.move(str(src), str(dst))
                    elif src.exists() and dst.exists():
                        shutil.copytree(src, dst, dirs_exist_ok=True)
                        shutil.rmtree(src)
                shutil.move(str(MC_SYMLINK), str(default_dir))
                self._ensure_instance_layout(default_dir)
                os.symlink(default_dir, MC_SYMLINK)
                if (default_dir / "icon.png").is_file():
                    cover_path = self._copy_cover(default_id, str(default_dir / "icon.png"))
                self._update_legacy_gamedir(default_dir)
                self._save_registry({
                    "active_id": default_id,
                    "instances": [
                        {
                            "id": default_id,
                            "name": "Principal",
                            "description": "Instância importada automaticamente de ~/.minecraft",
                            "image": cover_path,
                            "created_at": datetime.now().isoformat(timespec="seconds"),
                        }
                    ],
                })
                return

        if not MC_SYMLINK.exists() and not MC_SYMLINK.is_symlink():
            self._ensure_instance_layout(default_dir)
            os.symlink(default_dir, MC_SYMLINK)
            self._update_legacy_gamedir(default_dir)
            self._save_registry({
                "active_id": default_id,
                "instances": [
                    {
                        "id": default_id,
                        "name": "Principal",
                        "description": "Instância limpa inicial",
                        "image": "",
                        "created_at": datetime.now().isoformat(timespec="seconds"),
                    }
                ],
            })
            return

        self._save_registry({"active_id": "", "instances": []})

    def _read_legacy_profile(self) -> dict:
        profile: dict[str, str] = {}
        if not LEGACY_PROPS.exists():
            return profile
        for line in LEGACY_PROPS.read_text(encoding="utf-8").splitlines():
            if "=" not in line or line.lstrip().startswith("#"):
                continue
            k, v = line.split("=", 1)
            if k in LEGACY_PROFILE_KEYS:
                profile[k] = v
        return profile

    def _update_legacy_properties(self, updates: dict[str, str]) -> None:
        if not LEGACY_PROPS.exists():
            return
        bak = LEGACY_PROPS.with_suffix(".properties.bak")
        if not bak.exists():
            shutil.copy2(LEGACY_PROPS, bak)
        lines = LEGACY_PROPS.read_text(encoding="utf-8").splitlines(keepends=True)
        seen: set[str] = set()
        new_lines: list[str] = []
        for line in lines:
            replaced = False
            if "=" in line and not line.lstrip().startswith("#"):
                k = line.split("=", 1)[0]
                if k in updates:
                    new_lines.append(f"{k}={updates[k]}\n")
                    seen.add(k)
                    replaced = True
            if not replaced:
                new_lines.append(line)
        for k, v in updates.items():
            if k not in seen:
                new_lines.append(f"{k}={v}\n")
        LEGACY_PROPS.write_text("".join(new_lines), encoding="utf-8")

    def _update_legacy_gamedir(self, inst_path: Path) -> None:
        self._update_legacy_properties({"minecraft.gamedir": str(inst_path)})

    def sync_active_instance(self) -> dict:
        """Sincroniza alterações manuais e salva o perfil do Legacy da instância vigente."""
        active_id = self.get_active_id()
        if not active_id:
            raise RuntimeError("Nenhuma instância vigente para sincronizar.")
        inst = self.get_instance(active_id)
        if inst is None:
            raise RuntimeError(f"Instância vigente não encontrada: {active_id}")

        merged_items = 0
        # Se ~/.minecraft virou pasta real por fora, consolida de volta na instância vigente
        if MC_SYMLINK.is_dir() and not MC_SYMLINK.is_symlink():
            running, _ = is_minecraft_running()
            if running:
                raise RuntimeError(
                    "Feche o Minecraft e o Legacy antes de sincronizar uma pasta ~/.minecraft separada."
                )
            for item in MC_SYMLINK.iterdir():
                if item.name in SHARED_SUBDIRS:
                    dst_shared = SHARED_DIR / item.name
                    if item.is_dir() and not item.is_symlink():
                        shutil.copytree(item, dst_shared, dirs_exist_ok=True)
                    continue
                dst = inst.path / item.name
                if item.is_dir() and not item.is_symlink():
                    shutil.copytree(item, dst, dirs_exist_ok=True)
                elif item.is_file():
                    shutil.copy2(item, dst)
                merged_items += 1
            shutil.rmtree(MC_SYMLINK)
            os.symlink(inst.path, MC_SYMLINK)
        elif not MC_SYMLINK.exists() and not MC_SYMLINK.is_symlink():
            os.symlink(inst.path, MC_SYMLINK)

        self._ensure_instance_layout(inst.path)
        profile = self._read_legacy_profile()
        now = datetime.now().isoformat(timespec="seconds")

        reg = self._load_registry()
        for item in reg["instances"]:
            if item["id"] == active_id:
                item["legacy_profile"] = profile
                item["last_synced_at"] = now
                break
        self._save_registry(reg)

        return {
            "instance_name": inst.name,
            "merged_items": merged_items,
            "legacy_profile": profile,
            "last_synced_at": now,
            "mods_count": self.count_mods(inst),
        }

    def _load_registry(self) -> dict:
        with open(REGISTRY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

    def _save_registry(self, data: dict) -> None:
        tmp = REGISTRY_FILE.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, REGISTRY_FILE)

    def list_instances(self) -> list[Instance]:
        reg = self._load_registry()
        return [Instance(**item) for item in reg.get("instances", [])]

    def get_active_id(self) -> str:
        return self._load_registry().get("active_id", "")

    def get_instance(self, instance_id: str) -> Optional[Instance]:
        for inst in self.list_instances():
            if inst.id == instance_id:
                return inst
        return None

    def count_mods(self, inst: Instance) -> int:
        mods_dir = inst.path / "mods"
        if not mods_dir.is_dir():
            return 0
        return sum(1 for p in mods_dir.iterdir() if p.is_file() and p.suffix == ".jar")

    def _copy_cover(self, instance_id: str, src_image: str) -> str:
        if not src_image:
            return ""
        src = Path(src_image)
        if not src.is_file():
            return ""
        ext = src.suffix.lower() or ".png"
        dst = COVERS_DIR / f"{instance_id}{ext}"
        if src.resolve() != dst.resolve():
            # Remove covers antigos com outra extensão
            for old in COVERS_DIR.glob(f"{instance_id}.*"):
                old.unlink(missing_ok=True)
            shutil.copy2(src, dst)
        return str(dst)

    def _ensure_instance_layout(self, inst_dir: Path) -> None:
        inst_dir.mkdir(parents=True, exist_ok=True)
        for sub in SHARED_SUBDIRS:
            link = inst_dir / sub
            target = SHARED_DIR / sub
            if not link.exists() and not link.is_symlink():
                os.symlink(target, link)
        for sub in CLEAN_SUBDIRS:
            (inst_dir / sub).mkdir(exist_ok=True)
        lp = inst_dir / "launcher_profiles.json"
        if not lp.exists():
            lp.write_text('{"profiles":{},"selectedProfile":""}\n', encoding="utf-8")

    def create_instance(
        self,
        name: str,
        description: str = "",
        image_path: str = "",
        activate: bool = False,
    ) -> Instance:
        name = name.strip()
        if not name:
            raise ValueError("O nome da instância não pode ficar vazio.")

        reg = self._load_registry()
        existing_ids = {i["id"] for i in reg["instances"]}
        base_id = slugify(name)
        inst_id = base_id
        n = 2
        while inst_id in existing_ids or (INSTANCES_ROOT / inst_id).exists():
            inst_id = f"{base_id}-{n}"
            n += 1

        inst_dir = INSTANCES_ROOT / inst_id
        self._ensure_instance_layout(inst_dir)

        saved_cover = self._copy_cover(inst_id, image_path)
        inst = Instance(
            id=inst_id,
            name=name,
            description=description.strip(),
            image=saved_cover,
            created_at=datetime.now().isoformat(timespec="seconds"),
        )
        reg["instances"].append(asdict(inst))
        self._save_registry(reg)

        if activate:
            self.set_active_instance(inst.id)
        return inst

    def update_instance(
        self,
        instance_id: str,
        name: str,
        description: str = "",
        image_path: Optional[str] = None,
    ) -> Instance:
        name = name.strip()
        if not name:
            raise ValueError("O nome da instância não pode ficar vazio.")

        reg = self._load_registry()
        updated = None
        for item in reg["instances"]:
            if item["id"] == instance_id:
                item["name"] = name
                item["description"] = description.strip()
                if image_path is not None:
                    if image_path == "":
                        for old in COVERS_DIR.glob(f"{instance_id}.*"):
                            old.unlink(missing_ok=True)
                        item["image"] = ""
                    else:
                        item["image"] = self._copy_cover(instance_id, image_path)
                updated = Instance(**item)
                break
        if updated is None:
            raise ValueError(f"Instância não encontrada: {instance_id}")
        self._save_registry(reg)
        return updated

    def set_active_instance(self, instance_id: str, force: bool = False) -> Instance:
        if not force:
            running, _ = is_minecraft_running()
            if running:
                raise RuntimeError(
                    "Feche o Minecraft e o Legacy Launcher antes de trocar a instância vigente."
                )

        inst = self.get_instance(instance_id)
        if inst is None:
            raise ValueError(f"Instância não encontrada: {instance_id}")

        self._ensure_instance_layout(inst.path)

        # 1. Atualiza ~/.tlauncher/legacy.properties (gamedir + perfil salvo da instância)
        updates = {"minecraft.gamedir": str(inst.path)}
        if inst.legacy_profile:
            for k, v in inst.legacy_profile.items():
                if k in LEGACY_PROFILE_KEYS and v != "":
                    updates[k] = v
        self._update_legacy_properties(updates)

        # 2. Atualiza symlink ~/.minecraft -> instância vigente
        if MC_SYMLINK.is_symlink() or MC_SYMLINK.exists():
            if MC_SYMLINK.is_symlink():
                MC_SYMLINK.unlink()
            else:
                raise RuntimeError(
                    "~/.minecraft é uma pasta real (não symlink). Verifique antes de continuar."
                )
        os.symlink(inst.path, MC_SYMLINK)

        # 3. Persiste active_id
        reg = self._load_registry()
        reg["active_id"] = inst.id
        self._save_registry(reg)
        return inst

    def delete_instance(self, instance_id: str) -> None:
        reg = self._load_registry()
        if reg.get("active_id") == instance_id:
            raise RuntimeError(
                "Não é possível excluir a instância vigente. Ative outra instância primeiro."
            )

        inst = self.get_instance(instance_id)
        if inst is None:
            return

        # Remove pasta da instância (shutil.rmtree não segue symlinks para _shared)
        if inst.path.exists():
            for sub in SHARED_SUBDIRS:
                link = inst.path / sub
                if link.is_symlink():
                    link.unlink()
            shutil.rmtree(inst.path)

        for old in COVERS_DIR.glob(f"{instance_id}.*"):
            old.unlink(missing_ok=True)

        reg["instances"] = [i for i in reg["instances"] if i["id"] != instance_id]
        self._save_registry(reg)

    def record_play_session(self, instance_id: str, elapsed_seconds: int) -> None:
        """Soma o tempo jogado e atualiza o timestamp de última sessão."""
        reg = self._load_registry()
        now = datetime.now().isoformat(timespec="seconds")
        changed = False
        for item in reg["instances"]:
            if item["id"] == instance_id:
                item["playtime_seconds"] = int(item.get("playtime_seconds") or 0) + max(0, int(elapsed_seconds))
                item["last_played_at"] = now
                changed = True
                break
        if changed:
            self._save_registry(reg)

    def clone_instance(
        self,
        source_id: str,
        new_name: str,
        progress=None,
    ) -> Instance:
        """Clona uma instância existente (mods, configs, saves, versão e RAM) sem copiar caches/logs."""
        cb = progress or (lambda _f, _m: None)
        src = self.get_instance(source_id)
        if src is None:
            raise ValueError(f"Instância de origem não encontrada: {source_id}")

        new_name = new_name.strip()
        if not new_name:
            raise ValueError("Informe um nome para a instância duplicada.")

        cb(0.05, f"Preparando cópia de '{src.name}'…")
        cloned = self.create_instance(
            name=new_name,
            description=src.description,
            image_path=src.image,
            activate=False,
        )

        # Copia perfil do launcher (versão, RAM, Java)
        if src.legacy_profile:
            reg = self._load_registry()
            for item in reg["instances"]:
                if item["id"] == cloned.id:
                    item["legacy_profile"] = dict(src.legacy_profile)
                    break
            self._save_registry(reg)
            cloned.legacy_profile = dict(src.legacy_profile)

        skip_dirs = set(SHARED_SUBDIRS) | {"logs", ".cache", ".mixin.out", "particular_cache", "crash-reports"}
        items = [p for p in src.path.iterdir() if not p.is_symlink() and p.name not in skip_dirs]
        total = max(len(items), 1)

        for idx, entry in enumerate(items, start=1):
            dst = cloned.path / entry.name
            if entry.is_dir():
                shutil.copytree(entry, dst, symlinks=False, dirs_exist_ok=True)
            elif entry.is_file():
                shutil.copy2(entry, dst)
            cb(0.10 + 0.88 * (idx / total), f"Copiando {entry.name} ({idx}/{total})…")

        cb(1.0, "Instância duplicada com sucesso!")
        return cloned
