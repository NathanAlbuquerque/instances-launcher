#!/usr/bin/env python3
"""Busca e instalação de modpacks (Modrinth, CurseForge e arquivos locais .mrpack/.zip)."""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from instance_manager import INSTANCES_ROOT, Instance, InstanceManager

USER_AGENT = "MCInstances/1.0 (linux-desktop-app)"
SETTINGS_FILE = INSTANCES_ROOT / "settings.json"

ProgressCallback = Callable[[float, str], None]


@dataclass
class ModpackSearchResult:
    source: str  # "modrinth" | "curseforge"
    project_id: str
    slug: str
    title: str
    summary: str
    author: str
    downloads: int
    icon_url: str
    versions: list[str] = field(default_factory=list)
    loaders: list[str] = field(default_factory=list)


@dataclass
class ModpackVersion:
    source: str
    version_id: str
    name: str
    version_number: str
    game_versions: list[str]
    loaders: list[str]
    download_url: str
    filename: str
    date_published: str = ""


@dataclass
class InstallReport:
    instance: Instance
    mods_downloaded: int = 0
    overrides_extracted: int = 0
    mc_version: str = ""
    loader_info: str = ""
    manual_downloads: list[tuple[str, str]] = field(default_factory=list)  # (mod_name, url)


def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"curseforge_api_key": ""}


def save_settings(data: dict) -> None:
    INSTANCES_ROOT.mkdir(parents=True, exist_ok=True)
    tmp = SETTINGS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, SETTINGS_FILE)


def get_curseforge_api_key() -> str:
    return (load_settings().get("curseforge_api_key") or "").strip()


def set_curseforge_api_key(key: str) -> None:
    s = load_settings()
    s["curseforge_api_key"] = key.strip()
    save_settings(s)


def _http_json(url: str, headers: Optional[dict] = None, body: Optional[dict] = None, timeout: int = 20):
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore").strip()
        if exc.code == 403 and "curseforge.com" in url:
            raise RuntimeError(
                "CurseForge retornou 403 (API Key inválida ou ainda não ativa). "
                "Confira em console.curseforge.com → API Keys se a chave foi copiada inteira (começa com $2a$10$…) e se a conta/termos foram confirmados."
            ) from exc
        raise RuntimeError(f"Erro HTTP {exc.code}: {body or exc.reason}") from exc


def _download_file(url: str, dest: Path, expected_hashes: Optional[dict] = None, timeout: int = 60) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    if expected_hashes:
        if expected_hashes.get("sha512"):
            if hashlib.sha512(raw).hexdigest().lower() != expected_hashes["sha512"].lower():
                raise ValueError(f"Checksum SHA-512 inválido para {dest.name}")
        elif expected_hashes.get("sha1"):
            if hashlib.sha1(raw).hexdigest().lower() != expected_hashes["sha1"].lower():
                raise ValueError(f"Checksum SHA-1 inválido para {dest.name}")
    dest.write_bytes(raw)


def _safe_extract_prefix(zf: zipfile.ZipFile, prefix: str, dest_root: Path) -> int:
    count = 0
    dest_resolved = dest_root.resolve()
    for info in zf.infolist():
        if not info.filename.startswith(prefix):
            continue
        rel = info.filename[len(prefix):].lstrip("/")
        if not rel or info.is_dir():
            continue
        target = (dest_root / rel).resolve()
        if not str(target).startswith(str(dest_resolved) + os.sep):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
        count += 1
    return count


def _download_icon(icon_url: str, tmp_dir: Path) -> str:
    if not icon_url:
        return ""
    try:
        parsed = urllib.parse.urlparse(icon_url)
        ext = Path(parsed.path).suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".webp"):
            ext = ".png"
        dst = tmp_dir / f"cover{ext}"
        _download_file(icon_url, dst, timeout=15)
        return str(dst)
    except Exception:
        return ""


# =====================================================================
# MODRINTH
# =====================================================================

def search_modrinth(
    query: str = "",
    mc_version: str = "",
    loader: str = "",
    limit: int = 20,
) -> list[ModpackSearchResult]:
    facets = [["project_type:modpack"]]
    if mc_version and mc_version != "Todas":
        facets.append([f"versions:{mc_version}"])
    if loader and loader != "Todos":
        facets.append([f"categories:{loader.lower()}"])

    params = {
        "query": query.strip(),
        "facets": json.dumps(facets),
        "limit": str(limit),
        "index": "relevance" if query.strip() else "downloads",
    }
    url = "https://api.modrinth.com/v2/search?" + urllib.parse.urlencode(params)
    data = _http_json(url)
    results: list[ModpackSearchResult] = []
    for h in data.get("hits", []):
        cats = [c for c in h.get("categories", []) if c in ("forge", "neoforge", "fabric", "quilt")]
        results.append(
            ModpackSearchResult(
                source="modrinth",
                project_id=h["project_id"],
                slug=h["slug"],
                title=h["title"],
                summary=h.get("description", ""),
                author=h.get("author", ""),
                downloads=int(h.get("downloads", 0)),
                icon_url=h.get("icon_url") or "",
                versions=h.get("versions", []),
                loaders=cats,
            )
        )
    return results


def get_modrinth_versions(
    project_id: str,
    mc_version: str = "",
    loader: str = "",
) -> list[ModpackVersion]:
    params = {}
    if mc_version and mc_version != "Todas":
        params["game_versions"] = json.dumps([mc_version])
    if loader and loader != "Todos":
        params["loaders"] = json.dumps([loader.lower()])
    qs = ("?" + urllib.parse.urlencode(params)) if params else ""
    url = f"https://api.modrinth.com/v2/project/{project_id}/version{qs}"
    raw = _http_json(url)
    out: list[ModpackVersion] = []
    for v in raw[:30]:
        files = v.get("files", [])
        if not files:
            continue
        pf = next((f for f in files if f.get("primary")), files[0])
        out.append(
            ModpackVersion(
                source="modrinth",
                version_id=v["id"],
                name=v.get("name") or v.get("version_number", ""),
                version_number=v.get("version_number", ""),
                game_versions=v.get("game_versions", []),
                loaders=v.get("loaders", []),
                download_url=pf["url"],
                filename=pf["filename"],
                date_published=(v.get("date_published") or "")[:10],
            )
        )
    return out


# =====================================================================
# CURSEFORGE
# =====================================================================

CF_LOADERS = {"forge": 1, "fabric": 4, "quilt": 5, "neoforge": 6}


def search_curseforge(
    query: str = "",
    mc_version: str = "",
    loader: str = "",
    limit: int = 20,
) -> list[ModpackSearchResult]:
    api_key = get_curseforge_api_key()
    if not api_key:
        raise RuntimeError(
            "Configure sua API Key gratuita do CurseForge (em Configurações) para pesquisar no CurseForge."
        )
    params = {
        "gameId": "432",
        "classId": "4471",  # Modpacks
        "sortField": "2",   # Popularity
        "sortOrder": "desc",
        "pageSize": str(limit),
    }
    if query.strip():
        params["searchFilter"] = query.strip()
    if mc_version and mc_version != "Todas":
        params["gameVersion"] = mc_version
    if loader and loader != "Todos" and loader.lower() in CF_LOADERS:
        params["modLoaderType"] = str(CF_LOADERS[loader.lower()])

    url = "https://api.curseforge.com/v1/mods/search?" + urllib.parse.urlencode(params)
    data = _http_json(url, headers={"x-api-key": api_key})
    results: list[ModpackSearchResult] = []
    for m in data.get("data", []):
        authors = ", ".join(a.get("name", "") for a in m.get("authors", [])[:2])
        logo = (m.get("logo") or {}).get("thumbnailUrl") or (m.get("logo") or {}).get("url") or ""
        gvs = sorted({f.get("gameVersion", "") for f in m.get("latestFilesIndexes", []) if f.get("gameVersion")})
        results.append(
            ModpackSearchResult(
                source="curseforge",
                project_id=str(m["id"]),
                slug=m.get("slug", str(m["id"])),
                title=m["name"],
                summary=m.get("summary", ""),
                author=authors,
                downloads=int(m.get("downloadCount", 0)),
                icon_url=logo,
                versions=gvs,
            )
        )
    return results


def get_curseforge_versions(
    mod_id: str,
    mc_version: str = "",
    loader: str = "",
) -> list[ModpackVersion]:
    api_key = get_curseforge_api_key()
    if not api_key:
        raise RuntimeError("CurseForge API Key não configurada.")
    params = {"pageSize": "25"}
    if mc_version and mc_version != "Todas":
        params["gameVersion"] = mc_version
    if loader and loader != "Todos" and loader.lower() in CF_LOADERS:
        params["modLoaderType"] = str(CF_LOADERS[loader.lower()])

    url = f"https://api.curseforge.com/v1/mods/{mod_id}/files?" + urllib.parse.urlencode(params)
    data = _http_json(url, headers={"x-api-key": api_key})
    out: list[ModpackVersion] = []
    for f in data.get("data", []):
        dl = f.get("downloadUrl") or ""
        if not dl:
            continue
        gvs = [g for g in f.get("gameVersions", []) if g and g[0].isdigit()]
        lds = [g.lower() for g in f.get("gameVersions", []) if g.lower() in ("forge", "neoforge", "fabric", "quilt")]
        out.append(
            ModpackVersion(
                source="curseforge",
                version_id=str(f["id"]),
                name=f.get("displayName") or f.get("fileName", ""),
                version_number=f.get("displayName") or str(f["id"]),
                game_versions=gvs,
                loaders=lds,
                download_url=dl,
                filename=f.get("fileName", "modpack.zip"),
                date_published=(f.get("fileDate") or "")[:10],
            )
        )
    return out


# =====================================================================
# INSTALADORES (.mrpack, CurseForge .zip, MultiMC .zip)
# =====================================================================

def install_mrpack(
    mrpack_path: Path,
    manager: InstanceManager,
    name: Optional[str] = None,
    description: str = "",
    icon_path: str = "",
    progress: Optional[ProgressCallback] = None,
) -> InstallReport:
    cb = progress or (lambda _f, _m: None)
    cb(0.05, "Lendo manifesto do Modrinth (.mrpack)…")

    with zipfile.ZipFile(mrpack_path, "r") as zf:
        index = json.loads(zf.read("modrinth.index.json").decode("utf-8"))
        deps = index.get("dependencies", {})
        mc_ver = deps.get("minecraft", "")
        loader_parts = []
        for k in ("forge", "neoforge", "fabric-loader", "quilt-loader"):
            if k in deps:
                loader_parts.append(f"{k.replace('-loader', '').title()} {deps[k]}")
        loader_info = ", ".join(loader_parts)

        pack_name = (name or index.get("name") or mrpack_path.stem).strip()
        meta_desc = description.strip() or index.get("summary") or ""
        if mc_ver or loader_info:
            tag = " • ".join(x for x in (f"MC {mc_ver}" if mc_ver else "", loader_info) if x)
            meta_desc = f"{tag} — {meta_desc}".strip(" —")

        inst = manager.create_instance(
            name=pack_name,
            description=meta_desc,
            image_path=icon_path,
            activate=False,
        )

        # Filtrar arquivos client-side
        files = []
        for entry in index.get("files", []):
            env = entry.get("env") or {}
            if env.get("client") == "unsupported":
                continue
            downloads = entry.get("downloads") or []
            if not downloads:
                continue
            files.append(entry)

        total = len(files)
        downloaded = 0

        def fetch_one(entry: dict) -> None:
            rel = entry["path"].lstrip("/")
            dest = (inst.path / rel).resolve()
            if not str(dest).startswith(str(inst.path.resolve()) + os.sep):
                return
            last_err = None
            for dl_url in entry.get("downloads", []):
                try:
                    _download_file(dl_url, dest, expected_hashes=entry.get("hashes"))
                    return
                except Exception as exc:
                    last_err = exc
            if last_err:
                raise last_err

        cb(0.10, f"Baixando {total} arquivo(s) do modpack…")
        if total > 0:
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                futs = [pool.submit(fetch_one, e) for e in files]
                for fut in concurrent.futures.as_completed(futs):
                    fut.result()
                    downloaded += 1
                    frac = 0.10 + 0.75 * (downloaded / total)
                    cb(frac, f"Baixando mods ({downloaded}/{total})…")

        cb(0.88, "Extraindo configurações e overrides…")
        overrides = _safe_extract_prefix(zf, "overrides/", inst.path)
        overrides += _safe_extract_prefix(zf, "client-overrides/", inst.path)

    cb(1.0, "Instância pronta!")
    return InstallReport(
        instance=inst,
        mods_downloaded=downloaded,
        overrides_extracted=overrides,
        mc_version=mc_ver,
        loader_info=loader_info,
    )


def install_curseforge_zip(
    zip_path: Path,
    manager: InstanceManager,
    name: Optional[str] = None,
    description: str = "",
    icon_path: str = "",
    progress: Optional[ProgressCallback] = None,
) -> InstallReport:
    cb = progress or (lambda _f, _m: None)
    cb(0.05, "Lendo manifest.json do CurseForge…")

    with zipfile.ZipFile(zip_path, "r") as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        mc = manifest.get("minecraft") or {}
        mc_ver = mc.get("version", "")
        loaders = [l.get("id", "") for l in mc.get("modLoaders", []) if l.get("id")]
        loader_info = ", ".join(loaders)

        pack_name = (name or manifest.get("name") or zip_path.stem).strip()
        meta_desc = description.strip()
        if mc_ver or loader_info:
            tag = " • ".join(x for x in (f"MC {mc_ver}" if mc_ver else "", loader_info) if x)
            meta_desc = f"{tag} — {meta_desc}".strip(" —")

        inst = manager.create_instance(
            name=pack_name,
            description=meta_desc,
            image_path=icon_path,
            activate=False,
        )

        cf_files = manifest.get("files", [])
        api_key = get_curseforge_api_key()
        manual_downloads: list[tuple[str, str]] = []
        downloaded = 0

        if cf_files and api_key:
            cb(0.12, f"Consultando links de {len(cf_files)} mods no CurseForge…")
            file_ids = [f["fileID"] for f in cf_files]
            # Consulta em lotes de 50
            resolved_files = []
            for i in range(0, len(file_ids), 50):
                batch = file_ids[i : i + 50]
                resp = _http_json(
                    "https://api.curseforge.com/v1/mods/files",
                    headers={"x-api-key": api_key},
                    body={"fileIds": batch},
                )
                resolved_files.extend(resp.get("data", []))

            to_dl = []
            for info in resolved_files:
                url = info.get("downloadUrl")
                fname = info.get("fileName") or f"{info.get('id')}.jar"
                if url:
                    to_dl.append((url, inst.path / "mods" / fname))
                else:
                    mod_id = info.get("modId")
                    file_id = info.get("id")
                    manual_downloads.append(
                        (fname, f"https://www.curseforge.com/api/v1/mods/{mod_id}/files/{file_id}/download")
                    )

            total = len(to_dl)
            if total > 0:
                def dl_one(pair: tuple[str, Path]) -> None:
                    _download_file(pair[0], pair[1])

                with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                    futs = [pool.submit(dl_one, p) for p in to_dl]
                    for fut in concurrent.futures.as_completed(futs):
                        fut.result()
                        downloaded += 1
                        frac = 0.18 + 0.67 * (downloaded / total)
                        cb(frac, f"Baixando mods ({downloaded}/{total})…")
        elif cf_files and not api_key:
            manual_downloads.append(
                (
                    f"{len(cf_files)} mods do CurseForge não baixados",
                    "Configure sua API Key do CurseForge em Configurações para baixar os mods automaticamente.",
                )
            )

        overrides_folder = (manifest.get("overrides") or "overrides").strip("/") + "/"
        cb(0.88, "Extraindo overrides do modpack…")
        overrides = _safe_extract_prefix(zf, overrides_folder, inst.path)

    cb(1.0, "Instância pronta!")
    return InstallReport(
        instance=inst,
        mods_downloaded=downloaded,
        overrides_extracted=overrides,
        mc_version=mc_ver,
        loader_info=loader_info,
        manual_downloads=manual_downloads,
    )


def install_multimc_zip(
    zip_path: Path,
    manager: InstanceManager,
    name: Optional[str] = None,
    description: str = "",
    icon_path: str = "",
    progress: Optional[ProgressCallback] = None,
) -> InstallReport:
    cb = progress or (lambda _f, _m: None)
    cb(0.10, "Extraindo pacote MultiMC / Instances…")

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        prefix = ".minecraft/" if any(n.startswith(".minecraft/") for n in names) else "minecraft/"

        meta = {}
        if "instance_meta.json" in names:
            try:
                meta = json.loads(zf.read("instance_meta.json").decode("utf-8"))
            except Exception:
                meta = {}

        pack_name = (name or meta.get("name") or zip_path.stem).strip()
        pack_desc = description.strip() or meta.get("description") or f"Importado de {zip_path.name}"

        with tempfile.TemporaryDirectory(prefix="mc-import-") as tmp:
            extracted_cover = icon_path
            cover_member = meta.get("cover_file") or ""
            if not extracted_cover and cover_member and cover_member in names:
                tmp_cover = Path(tmp) / Path(cover_member).name
                tmp_cover.write_bytes(zf.read(cover_member))
                extracted_cover = str(tmp_cover)

            inst = manager.create_instance(
                name=pack_name,
                description=pack_desc,
                image_path=extracted_cover,
                activate=False,
            )

        extracted = _safe_extract_prefix(zf, prefix, inst.path)

        if not inst.image and (inst.path / "icon.png").is_file():
            manager.update_instance(inst.id, inst.name, inst.description, str(inst.path / "icon.png"))

    cb(1.0, "Instância pronta!")
    return InstallReport(
        instance=inst,
        mods_downloaded=manager.count_mods(inst),
        overrides_extracted=extracted,
    )


EXPORT_SKIP_DIRS = {
    "assets",
    "libraries",
    "versions",
    "logs",
    ".cache",
    ".mixin.out",
    "particular_cache",
    "crash-reports",
    "server-resource-packs",
}
EXPORT_PERSONAL_TOP = {
    "options.txt",
    "servers.dat",
    "servers.dat.bak",
    "servers.dat_old",
    "xaero",
    "XaeroWaypoints_BACKUP240807",
    "cherishedworlds-favorites.dat",
}


def export_instance_zip(
    inst: Instance,
    output_zip: Path,
    include_saves: bool = False,
    include_personal: bool = False,
    progress: Optional[ProgressCallback] = None,
) -> tuple[int, int]:
    """Exporta uma instância como .zip compatível com Instances e MultiMC/Prism.

    Retorna (arquivos_exportados, tamanho_em_bytes).
    """
    cb = progress or (lambda _f, _m: None)
    cb(0.02, "Mapeando arquivos da instância…")

    inst_root = inst.path
    files_to_pack: list[tuple[Path, str]] = []

    for entry in sorted(inst_root.iterdir()):
        # Nunca segue symlinks (ex: assets/libraries/versions compartilhados)
        if entry.is_symlink():
            continue
        name = entry.name
        if name in EXPORT_SKIP_DIRS:
            continue
        if not include_saves and name == "saves":
            continue
        if not include_personal and name in EXPORT_PERSONAL_TOP:
            continue

        if entry.is_file():
            files_to_pack.append((entry, f".minecraft/{name}"))
        elif entry.is_dir():
            for root, dirs, files in os.walk(entry, followlinks=False):
                dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
                for fn in files:
                    fp = Path(root) / fn
                    if fp.is_symlink():
                        continue
                    rel = fp.relative_to(inst_root).as_posix()
                    files_to_pack.append((fp, f".minecraft/{rel}"))

    total = max(len(files_to_pack), 1)
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = output_zip.with_suffix(".zip.tmp")

    cover_member = ""
    cover_src = Path(inst.image) if inst.image and Path(inst.image).is_file() else None
    if cover_src:
        cover_member = f"cover{cover_src.suffix.lower() or '.png'}"

    meta = {
        "format": "instances-pack-v1",
        "id": inst.id,
        "name": inst.name,
        "description": inst.description,
        "cover_file": cover_member,
        "include_saves": include_saves,
        "include_personal": include_personal,
    }

    written = 0
    try:
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.writestr("instance_meta.json", json.dumps(meta, indent=2, ensure_ascii=False))
            if cover_src and cover_member:
                zf.write(cover_src, cover_member)

            for idx, (src, arcname) in enumerate(files_to_pack, start=1):
                # Arquivos .jar já são comprimidos: ZIP_STORED acelera muito a exportação
                comp = zipfile.ZIP_STORED if src.suffix.lower() in (".jar", ".zip", ".png", ".jpg", ".webp", ".ogg") else zipfile.ZIP_DEFLATED
                zf.write(src, arcname, compress_type=comp)
                written += 1
                if idx == total or idx % 25 == 0:
                    cb(0.05 + 0.93 * (idx / total), f"Empacotando ({idx}/{total} arquivos)…")
        os.replace(tmp_zip, output_zip)
    except Exception:
        tmp_zip.unlink(missing_ok=True)
        raise

    cb(1.0, "Exportação concluída!")
    return written, output_zip.stat().st_size


def install_local_archive(
    archive_path: Path,
    manager: InstanceManager,
    name: Optional[str] = None,
    description: str = "",
    icon_path: str = "",
    progress: Optional[ProgressCallback] = None,
) -> InstallReport:
    with zipfile.ZipFile(archive_path, "r") as zf:
        names = set(zf.namelist())
    if "modrinth.index.json" in names:
        return install_mrpack(archive_path, manager, name, description, icon_path, progress)
    if "manifest.json" in names:
        return install_curseforge_zip(archive_path, manager, name, description, icon_path, progress)
    if any(n.startswith(".minecraft/") or n.startswith("minecraft/") for n in names):
        return install_multimc_zip(archive_path, manager, name, description, icon_path, progress)
    raise ValueError("Formato de arquivo não reconhecido (esperado .mrpack, CurseForge .zip ou MultiMC .zip).")


def install_from_remote(
    modpack: ModpackSearchResult,
    version: ModpackVersion,
    manager: InstanceManager,
    progress: Optional[ProgressCallback] = None,
) -> InstallReport:
    cb = progress or (lambda _f, _m: None)
    with tempfile.TemporaryDirectory(prefix="mc-pack-") as tmp:
        tmp_dir = Path(tmp)
        cb(0.02, f"Baixando pacote {version.filename}…")
        archive_path = tmp_dir / version.filename
        _download_file(version.download_url, archive_path, timeout=180)
        icon_path = _download_icon(modpack.icon_url, tmp_dir)

        if version.source == "modrinth":
            return install_mrpack(
                archive_path,
                manager,
                name=modpack.title,
                description=modpack.summary,
                icon_path=icon_path,
                progress=cb,
            )
        return install_curseforge_zip(
            archive_path,
            manager,
            name=modpack.title,
            description=modpack.summary,
            icon_path=icon_path,
            progress=cb,
        )
