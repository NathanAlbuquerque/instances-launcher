#!/usr/bin/env python3
"""Motor independente de instalação e execução do Minecraft (sem depender do Legacy Launcher)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

# Carrega vendor/ embutido (minecraft-launcher-lib)
_VENDOR_DIR = Path(__file__).resolve().parent / "vendor"
if _VENDOR_DIR.is_dir() and str(_VENDOR_DIR) not in sys.path:
    sys.path.insert(0, str(_VENDOR_DIR))

import minecraft_launcher_lib as mll  # noqa: E402

from instance_manager import Instance, InstanceManager, SHARED_DIR  # noqa: E402
from modpack_installer import load_settings, save_settings  # noqa: E402

ProgressCb = Callable[[float, str], None]

GAMEMODERUN = shutil.which("gamemoderun") or (
    "/usr/games/gamemoderun" if Path("/usr/games/gamemoderun").is_file() else ""
)

OPTIMIZED_GC_ARGS = [
    "-XX:+UseG1GC",
    "-XX:+ParallelRefProcEnabled",
    "-XX:MaxGCPauseMillis=200",
    "-XX:+UnlockExperimentalVMOptions",
    "-XX:+DisableExplicitGC",
    "-XX:G1NewSizePercent=30",
    "-XX:G1MaxNewSizePercent=40",
    "-XX:G1HeapRegionSize=8M",
    "-XX:G1ReservePercent=20",
    "-XX:InitiatingHeapOccupancyPercent=15",
]


@dataclass
class JavaInstallation:
    path: str
    major: int
    label: str


def get_launcher_settings() -> dict:
    s = load_settings()
    s.setdefault("username", "NRAlbukas")
    s.setdefault("default_ram_mb", 7168)
    s.setdefault("use_discrete_gpu", True)
    s.setdefault("use_gamemode", True)
    return s


def update_launcher_settings(**kwargs) -> dict:
    s = get_launcher_settings()
    s.update(kwargs)
    save_settings(s)
    return s


def offline_uuid(username: str) -> str:
    """Gera o UUID offline padrão do Minecraft (UUIDv3 de 'OfflinePlayer:<nick>')."""
    return str(uuid.uuid3(uuid.NAMESPACE_DNS, f"OfflinePlayer:{username}"))


def _probe_java_major(java_bin: Path) -> Optional[int]:
    try:
        out = subprocess.check_output(
            [str(java_bin), "-version"],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=5,
        )
        m = re.search(r'version "(\d+)(?:\.(\d+))?', out)
        if m:
            first = int(m.group(1))
            if first == 1 and m.group(2):
                return int(m.group(2))
            return first
    except Exception:
        return None
    return None


def discover_javas() -> list[JavaInstallation]:
    """Localiza instalações Java disponíveis no sistema e no diretório do usuário."""
    candidates: list[Path] = []
    home = Path.home()

    search_roots = [
        home / ".local",
        home / ".local" / "share" / "mise" / "installs" / "java",
        SHARED_DIR / "runtime",
        Path("/usr/lib/jvm"),
    ]
    for root in search_roots:
        if not root.is_dir():
            continue
        for java_bin in root.glob("**/bin/java"):
            if java_bin.is_file() and os.access(java_bin, os.X_OK):
                candidates.append(java_bin)

    sys_java = shutil.which("java")
    if sys_java:
        candidates.append(Path(sys_java))

    seen_real: set[str] = set()
    found: list[JavaInstallation] = []
    for cand in candidates:
        try:
            real = str(cand.resolve())
        except Exception:
            real = str(cand)
        if real in seen_real:
            continue
        seen_real.add(real)
        major = _probe_java_major(cand)
        if major is not None:
            found.append(JavaInstallation(path=real, major=major, label=f"Java {major} ({real})"))

    found.sort(key=lambda j: j.major)
    return found


def _required_java_major(version_id: str) -> int:
    """Determina a versão Java recomendada conforme a versão do Minecraft."""
    m = re.search(r"1\.(\d+)(?:\.(\d+))?", version_id)
    if not m:
        return 17
    minor = int(m.group(1))
    patch = int(m.group(2) or 0)
    if minor >= 21 or (minor == 20 and patch >= 5):
        return 21
    if minor >= 18:
        return 17
    return 17


def pick_java_for_version(version_id: str, custom_path: str = "") -> str:
    if custom_path and Path(custom_path).is_file():
        return custom_path

    javas = discover_javas()
    if not javas:
        raise RuntimeError("Nenhuma instalação do Java encontrada no sistema.")

    req = _required_java_major(version_id)
    # 1. Match exato (ex: Java 17 para 1.20.1 ou Java 21 para 1.21.1)
    for j in javas:
        if j.major == req:
            return j.path
    # 2. Para 1.21+, aceita Java >= 21 (ex: Java 25 instalado no Ubuntu 26.04)
    if req >= 21:
        for j in javas:
            if j.major >= 21:
                return j.path
    # 3. Fallback: maior versão disponível >= req, ou a última instalada
    for j in javas:
        if j.major >= req:
            return j.path
    return javas[-1].path


def list_installed_versions() -> list[str]:
    """Lista versões já instaladas em ~/.minecraft-shared/versions."""
    try:
        vers = mll.utils.get_installed_versions(str(SHARED_DIR))
        return sorted((v["id"] for v in vers), key=lambda s: s.lower())
    except Exception:
        return []


def list_release_mc_versions(limit: int = 25) -> list[str]:
    """Retorna versões release do Minecraft disponíveis na Mojang."""
    try:
        vers = mll.utils.get_version_list()
        releases = [v["id"] for v in vers if v.get("type") == "release"]
        return releases[:limit]
    except Exception:
        return ["1.21.4", "1.21.1", "1.20.4", "1.20.1", "1.19.2", "1.18.2", "1.16.5"]


def list_supported_loaders() -> list[str]:
    return ["Vanilla", "Forge", "NeoForge", "Fabric", "Quilt"]


def install_version(
    mc_version: str,
    loader: str = "Vanilla",
    progress: Optional[ProgressCb] = None,
) -> str:
    """Instala uma versão Vanilla ou com Mod Loader em ~/.minecraft-shared e retorna o version_id."""
    cb = progress or (lambda _f, _m: None)
    state = {"max": 100, "cur": 0, "status": "Preparando instalação…"}

    def set_status(text: str) -> None:
        state["status"] = text
        frac = state["cur"] / max(state["max"], 1)
        cb(min(0.98, max(0.02, frac)), text)

    def set_progress(val: int) -> None:
        state["cur"] = val
        frac = state["cur"] / max(state["max"], 1)
        cb(min(0.98, max(0.02, frac)), state["status"])

    def set_max(val: int) -> None:
        state["max"] = max(1, val)

    callbacks = {
        "setStatus": set_status,
        "setProgress": set_progress,
        "setMax": set_max,
    }

    loader_key = loader.strip().lower()
    if loader_key == "vanilla":
        cb(0.05, f"Instalando Minecraft {mc_version} (Vanilla)…")
        mll.install.install_minecraft_version(mc_version, str(SHARED_DIR), callback=callbacks)
        cb(1.0, f"Minecraft {mc_version} instalado!")
        return mc_version

    mod_loader = mll.mod_loader.get_mod_loader(loader_key)
    cb(0.05, f"Instalando {loader} para Minecraft {mc_version}…")
    before = set(list_installed_versions())
    java_exec = pick_java_for_version(mc_version)
    mod_loader.install(
        mc_version,
        str(SHARED_DIR),
        callback=callbacks,
        java=java_exec,
    )
    after = set(list_installed_versions())
    created = sorted(after - before)
    installed_id = created[-1] if created else mod_loader.get_installed_version(
        mc_version, mod_loader.get_latest_loader_version(mc_version)
    )
    cb(1.0, f"{installed_id} instalado!")
    return installed_id


def get_instance_version_id(inst: Instance) -> str:
    """Obtém a versão configurada da instância (ou tenta inferir das instaladas)."""
    prof = inst.legacy_profile or {}
    ver = (prof.get("login.version") or "").strip()
    if ver:
        return ver
    installed = list_installed_versions()
    if len(installed) == 1:
        return installed[0]
    return ""


def get_instance_ram_mb(inst: Instance) -> int:
    prof = inst.legacy_profile or {}
    raw = str(prof.get("minecraft.xmx") or "").strip()
    if raw.isdigit():
        return max(1024, int(raw))
    return int(get_launcher_settings().get("default_ram_mb", 7168))


def save_instance_launch_config(
    manager: InstanceManager,
    inst_id: str,
    *,
    version_id: str,
    ram_mb: int,
    java_path: str = "",
) -> None:
    """Persiste versão, RAM e Java escolhidos diretamente na instância."""
    reg = manager._load_registry()
    for item in reg["instances"]:
        if item["id"] == inst_id:
            prof = dict(item.get("legacy_profile") or {})
            prof["login.version"] = version_id.strip()
            prof["minecraft.xmx"] = str(int(ram_mb))
            if java_path.strip():
                prof["java.path"] = java_path.strip()
            else:
                prof.pop("java.path", None)
            item["legacy_profile"] = prof
            break
    manager._save_registry(reg)


def _sanitize_bootstrap_classpath(cmd: list[str]) -> list[str]:
    """Remove jars duplicados do -cp no Forge/NeoForge (BootstrapLauncher).

    Versões instaladas pelo Legacy Launcher listam client-slim/client-srg/forge-client
    em `libraries` no JSON da versão; colocá-los no -cp faz o JPMS carregar os módulos
    `client` e `minecraft` em duplicidade (ResolutionException).
    """
    if "cpw.mods.bootstraplauncher.BootstrapLauncher" not in cmd:
        return cmd

    skip_patterns = (
        re.compile(r"client-[^/]+-(?:slim|srg)\.jar$"),
        re.compile(r"forge-[^/]+-client\.jar$"),
        re.compile(r"/versions/[^/]+/[^/]+\.jar$"),
    )
    out = list(cmd)
    for i, arg in enumerate(out):
        if arg == "-cp" and i + 1 < len(out):
            entries = out[i + 1].split(os.pathsep)
            filtered = [
                e for e in entries if not any(pat.search(e.replace("\\", "/")) for pat in skip_patterns)
            ]
            out[i + 1] = os.pathsep.join(filtered)
            break
    return out


def launch_instance(
    manager: InstanceManager,
    inst: Instance,
    *,
    version_id: Optional[str] = None,
    ram_mb: Optional[int] = None,
    username: Optional[str] = None,
) -> tuple[subprocess.Popen, list[str], str]:
    """Ativa a instância e inicia o Minecraft diretamente (sem Legacy Launcher)."""
    settings = get_launcher_settings()
    ver = (version_id or get_instance_version_id(inst)).strip()
    if not ver:
        raise RuntimeError(
            f"Nenhuma versão do Minecraft configurada para '{inst.name}'. "
            "Clique em 'Configurar / Versão' (ícone de engrenagem no card ou botão Versões) para escolher ou instalar uma versão."
        )

    installed = list_installed_versions()
    if ver not in installed:
        raise RuntimeError(
            f"A versão '{ver}' ainda não está instalada em ~/.minecraft-shared/versions.\n"
            "Use o botão 'Versões' na barra superior para instalar essa versão automaticamente."
        )

    # Ativa a instância (atualiza symlink ~/.minecraft -> instância)
    manager.set_active_instance(inst.id, force=False)

    nick = (username or settings.get("username") or "Player").strip()
    mem = int(ram_mb or get_instance_ram_mb(inst))
    custom_java = str((inst.legacy_profile or {}).get("java.path") or "")
    java_exec = pick_java_for_version(ver, custom_java)

    xms = min(2048, max(512, mem // 3))
    jvm_args = [f"-Xms{xms}M", f"-Xmx{mem}M", *OPTIMIZED_GC_ARGS]

    options = {
        "username": nick,
        "uuid": offline_uuid(nick),
        "token": "0",
        "executablePath": java_exec,
        "jvmArguments": jvm_args,
        "launcherName": "Instances",
        "launcherVersion": "2.2.0",
    }

    cmd = _sanitize_bootstrap_classpath(
        mll.command.get_minecraft_command(ver, str(inst.path), options)
    )

    if settings.get("use_gamemode", True) and GAMEMODERUN:
        cmd = [GAMEMODERUN, *cmd]

    env = os.environ.copy()
    if settings.get("use_discrete_gpu", True):
        env["__NV_PRIME_RENDER_OFFLOAD"] = "1"
        env["__GLX_VENDOR_LIBRARY_NAME"] = "nvidia"
        env["__VK_LAYER_NV_optimus"] = "NVIDIA_only"

    proc = subprocess.Popen(
        cmd,
        cwd=str(inst.path),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    return proc, cmd, java_exec
