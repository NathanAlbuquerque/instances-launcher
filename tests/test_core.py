"""Testes unitários e de integração para os módulos core do Instances Launcher.

Todos os testes rodam em diretórios temporários isolados (via HOME temporário),
nunca alterando arquivos reais do usuário.
"""

from __future__ import annotations

import importlib
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


def _make_fake_mod_jar(path: Path, *, loader: str = "forge", mod_id: str = "exemplo", name: str = "Exemplo Mod", version: str = "1.2.3") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        if loader == "forge":
            zf.writestr(
                "META-INF/mods.toml",
                f'modLoader="javafml"\n[[mods]]\nmodId="{mod_id}"\nversion="{version}"\ndisplayName="{name}"\ndescription="Mod de teste."\n',
            )
        elif loader == "neoforge":
            zf.writestr(
                "META-INF/neoforge.mods.toml",
                f'modLoader="javafml"\n[[mods]]\nmodId="{mod_id}"\nversion="{version}"\ndisplayName="{name}"\ndescription="Mod NeoForge."\n',
            )
        elif loader == "fabric":
            zf.writestr(
                "fabric.mod.json",
                f'{{"schemaVersion":1,"id":"{mod_id}","version":"{version}","name":"{name}","description":"Mod Fabric."}}',
            )


class IsolatedHomeTestCase(unittest.TestCase):
    """Base que redireciona HOME para um diretório temporário e recarrega os módulos."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="instances-test-")
        self.fake_home = Path(self._tmp.name)
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = str(self.fake_home)

        import instance_manager
        import mod_manager
        import modpack_installer
        import launcher_engine

        self.im = importlib.reload(instance_manager)
        self.mm = importlib.reload(mod_manager)
        self.mi = importlib.reload(modpack_installer)
        self.le = importlib.reload(launcher_engine)

    def tearDown(self) -> None:
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        self._tmp.cleanup()


class TestInstanceManager(IsolatedHomeTestCase):
    def test_first_run_migrates_existing_dot_minecraft(self) -> None:
        mc = self.fake_home / ".minecraft"
        (mc / "assets").mkdir(parents=True)
        (mc / "libraries").mkdir(parents=True)
        (mc / "versions").mkdir(parents=True)
        (mc / "mods").mkdir(parents=True)
        (mc / "mods" / "alpha.jar").write_bytes(b"jar")

        mgr = self.im.InstanceManager()
        self.assertEqual(mgr.get_active_id(), "principal")
        self.assertTrue(mc.is_symlink())
        self.assertTrue((self.fake_home / ".minecraft-shared" / "assets").is_dir())
        principal = mgr.get_instance("principal")
        self.assertIsNotNone(principal)
        self.assertEqual(mgr.count_mods(principal), 1)

    def test_create_activate_playtime_clone_and_delete(self) -> None:
        mgr = self.im.InstanceManager()
        a = mgr.create_instance("Pack A", "Descrição A", image_path=str(ROOT_DIR / "icon.svg"))
        _make_fake_mod_jar(a.path / "mods" / "mod_a.jar", mod_id="moda", name="Mod A")
        (a.path / "logs").mkdir(exist_ok=True)
        (a.path / "logs" / "latest.log").write_text("ruido", encoding="utf-8")

        mgr.set_active_instance(a.id, force=True)
        self.assertEqual(mgr.get_active_id(), a.id)
        self.assertEqual((self.fake_home / ".minecraft").resolve(), a.path.resolve())

        # Não deve permitir excluir a instância vigente
        with self.assertRaises(RuntimeError):
            mgr.delete_instance(a.id)

        # Registra tempo de jogo
        mgr.record_play_session(a.id, 3660)
        a_reloaded = mgr.get_instance(a.id)
        self.assertEqual(a_reloaded.playtime_seconds, 3660)
        self.assertTrue(a_reloaded.last_played_at)

        # Clona instância (copia mods, ignora logs, zera playtime, preserva symlinks compartilhados)
        b = mgr.clone_instance(a.id, "Pack A (Cópia)")
        self.assertTrue((b.path / "mods" / "mod_a.jar").is_file())
        self.assertFalse((b.path / "logs" / "latest.log").exists())
        self.assertTrue((b.path / "assets").is_symlink())
        self.assertEqual(b.playtime_seconds, 0)

        # Exclui cópia inativa sem afetar ~/.minecraft-shared
        mgr.delete_instance(b.id)
        self.assertFalse(b.path.exists())
        self.assertTrue((self.fake_home / ".minecraft-shared" / "assets").is_dir())


class TestLauncherEngine(IsolatedHomeTestCase):
    def test_offline_uuid_is_deterministic(self) -> None:
        u1 = self.le.offline_uuid("NRAlbukas")
        u2 = self.le.offline_uuid("NRAlbukas")
        u3 = self.le.offline_uuid("OutroNick")
        self.assertEqual(u1, u2)
        self.assertNotEqual(u1, u3)

    def test_required_java_major(self) -> None:
        self.assertEqual(self.le._required_java_major("Forge 1.20.1"), 17)
        self.assertEqual(self.le._required_java_major("1.20.4-fabric"), 17)
        self.assertEqual(self.le._required_java_major("1.20.5"), 21)
        self.assertEqual(self.le._required_java_major("1.21.1-neoforge-21.1.259"), 21)

    def test_sanitize_bootstrap_classpath_removes_duplicates(self) -> None:
        cp = os.pathsep.join(
            [
                "/mc/libraries/net/minecraftforge/fmlloader/fmlloader.jar",
                "/mc/libraries/net/minecraft/client/1.20.1/client-1.20.1-20230612-slim.jar",
                "/mc/libraries/net/minecraft/client/1.20.1/client-1.20.1-20230612-srg.jar",
                "/mc/libraries/net/minecraftforge/forge/1.20.1/forge-1.20.1-47.4.29-client.jar",
                "/mc/versions/1.20.1/1.20.1.jar",
            ]
        )
        cmd = ["java", "-cp", cp, "cpw.mods.bootstraplauncher.BootstrapLauncher"]
        clean = self.le._sanitize_bootstrap_classpath(cmd)
        clean_entries = clean[clean.index("-cp") + 1].split(os.pathsep)
        self.assertEqual(clean_entries, ["/mc/libraries/net/minecraftforge/fmlloader/fmlloader.jar"])

    def test_sanitize_bootstrap_classpath_ignores_vanilla(self) -> None:
        cmd = ["java", "-cp", "/mc/versions/1.20.1/1.20.1.jar", "net.minecraft.client.main.Main"]
        self.assertEqual(self.le._sanitize_bootstrap_classpath(cmd), cmd)


class TestModManager(IsolatedHomeTestCase):
    def test_inspect_toggle_and_delete_mods(self) -> None:
        mgr = self.im.InstanceManager()
        inst = mgr.create_instance("ModTest")
        _make_fake_mod_jar(inst.path / "mods" / "forge_mod.jar", loader="forge", mod_id="fmod", name="Forge Mod", version="2.0")
        _make_fake_mod_jar(inst.path / "mods" / "neo_mod.jar", loader="neoforge", mod_id="nmod", name="Neo Mod", version="3.1")
        _make_fake_mod_jar(inst.path / "mods" / "fab_mod.jar", loader="fabric", mod_id="fabmod", name="Fabric Mod", version="0.9")

        mods = self.mm.list_instance_mods(inst.path)
        self.assertEqual(len(mods), 3)
        by_id = {m.mod_id: m for m in mods}
        self.assertEqual(by_id["fmod"].loader, "Forge")
        self.assertEqual(by_id["nmod"].loader, "NeoForge")
        self.assertEqual(by_id["fabmod"].loader, "Fabric")

        # Toggle desativa (.jar -> .jar.disabled) e reativa
        self.mm.toggle_mod(by_id["fmod"], False)
        self.assertFalse(by_id["fmod"].enabled)
        self.assertTrue(by_id["fmod"].filename.endswith(".jar.disabled"))
        self.mm.toggle_mod(by_id["fmod"], True)
        self.assertTrue(by_id["fmod"].enabled)
        self.assertTrue(by_id["fmod"].filename.endswith(".jar"))

        # Excluir remove o arquivo
        self.mm.delete_mod(by_id["fabmod"])
        self.assertEqual(len(self.mm.list_instance_mods(inst.path)), 2)


class TestExportImportRoundTrip(IsolatedHomeTestCase):
    def test_export_and_import_preserves_metadata_and_skips_saves(self) -> None:
        mgr = self.im.InstanceManager()
        src = mgr.create_instance("Meu Modpack", "Descrição preservada", image_path=str(ROOT_DIR / "icon.svg"))
        _make_fake_mod_jar(src.path / "mods" / "sample.jar", mod_id="sample", name="Sample")
        (src.path / "config" / "sample.toml").write_text("enabled = true\n", encoding="utf-8")
        (src.path / "saves" / "mundo1").mkdir(parents=True)
        (src.path / "saves" / "mundo1" / "level.dat").write_bytes(b"save")

        out_zip = self.fake_home / "exportado.zip"
        count, size = self.mi.export_instance_zip(src, out_zip, include_saves=False, include_personal=False)
        self.assertGreaterEqual(count, 2)
        self.assertGreater(size, 0)

        report = self.mi.install_local_archive(out_zip, mgr)
        imp = report.instance
        self.assertEqual(imp.name, "Meu Modpack")
        self.assertEqual(imp.description, "Descrição preservada")
        self.assertTrue(imp.image and Path(imp.image).is_file())
        self.assertTrue((imp.path / "mods" / "sample.jar").is_file())
        self.assertEqual((imp.path / "config" / "sample.toml").read_text(encoding="utf-8").strip(), "enabled = true")
        self.assertFalse((imp.path / "saves" / "mundo1").exists())


if __name__ == "__main__":
    unittest.main()
