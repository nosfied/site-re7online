import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch


INSTALLER_PATH = (Path(__file__).resolve().parents[1] /
                  "install-capacity-proc-observer-builder-a838bd33.py")
SPEC = importlib.util.spec_from_file_location("builder_installer", INSTALLER_PATH)
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)
EXTERNAL_INSTALLER_PATH = (Path(__file__).resolve().parents[1] /
                           "install-capacity-proc-observer-external-administrative.py")
EXTERNAL_SPEC = importlib.util.spec_from_file_location(
    "external_administrative_installer", EXTERNAL_INSTALLER_PATH)
external_installer = importlib.util.module_from_spec(EXTERNAL_SPEC)
EXTERNAL_SPEC.loader.exec_module(external_installer)


class BuilderObserverInstaller(unittest.TestCase):
    def setUp(self):
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        base = temp / "usr-local"
        base.mkdir(mode=0o755)
        custody = temp / "custody"
        custody.mkdir(mode=0o700)
        installer_copy = custody / INSTALLER_PATH.name
        source = custody / "capacity-proc-observer-builder-a838bd33.py"
        shutil.copyfile(INSTALLER_PATH, installer_copy)
        shutil.copyfile(Path(__file__).resolve().parents[1] /
                        "capacity-proc-observer-builder-a838bd33.py", source)
        installer_copy.chmod(0o600)
        source.chmod(0o600)
        target = base / "libexec/re7online/capacity-proc-observer.py"
        self.enterContext(patch.multiple(
            installer, INSTALLER=installer_copy, SOURCE=source,
            SOURCE_SHA256=installer.digest(source.read_bytes()), TARGET_BASE=base,
            TARGET=target,
            TEMPORARY=target.with_name(".capacity-proc-observer.py.a838bd33.installing"),
            ROOT_UID=os.getuid(), ROOT_GID=os.getgid()))
        self.target = target

    def test_install_and_recover_without_sudoers_change(self):
        first = installer.install()
        self.assertEqual(first["state"], "INSTALLED")
        self.assertEqual(first["kind"], "DISPOSABLE_BUILDER_DURABLE_PROC_V5_INSTALLATION")
        self.assertEqual(first["helper"]["mode"], "0500")
        self.assertFalse(first["sudoersChanged"])
        inode = first["helper"]["inode"]
        second = installer.install()
        self.assertEqual(second["state"], "RECOVERED")
        self.assertEqual(second["helper"]["inode"], inode)
        self.assertEqual(second["createdDirectories"], [])

    def test_successor_is_bound_to_the_installed_durable_v4_helper(self):
        self.assertEqual(installer.PREDECESSOR_SHA256,
                         "49c5f6f04bb4bcc6c76b008cbc6b52d93616779b44e0bbf46a18c07cd2ffdd74")
        self.assertEqual(installer.INSTALLED_V5_PREDECESSOR_SHA256,
                         "3d4d8953279c090aedaf45e933c9060cc0c81fa966dfc11f8b2ae995629f042e")
        self.assertEqual(installer.SOURCE_SHA256,
                         installer.digest(installer.SOURCE.read_bytes()))

    def test_foreign_existing_target_is_denied(self):
        self.target.parent.mkdir(parents=True, mode=0o755)
        self.target.write_bytes(b"foreign")
        self.target.chmod(0o500)
        with self.assertRaisesRegex(RuntimeError, "IDENTITY"):
            installer.install()
        self.assertEqual(self.target.read_bytes(), b"foreign")

    def test_authenticated_predecessor_is_atomically_upgraded(self):
        installer.ensure_target_parent()
        predecessor = b"authenticated historical observer\n"
        self.target.write_bytes(predecessor)
        self.target.chmod(0o500)
        old_inode = self.target.stat().st_ino
        with patch.object(installer, "PREDECESSOR_SHA256", installer.digest(predecessor)):
            result = installer.install()
        self.assertEqual(result["state"], "UPGRADED")
        self.assertEqual(result["helper"]["sha256"], installer.SOURCE_SHA256)
        self.assertNotEqual(self.target.stat().st_ino, old_inode)
        self.assertEqual(self.target.read_bytes(), installer.SOURCE.read_bytes())
        self.assertFalse(installer.TEMPORARY.exists())


    def test_installed_v5_predecessor_is_atomically_upgraded(self):
        installer.ensure_target_parent()
        predecessor = b"authenticated installed v5 observer\n"
        self.target.write_bytes(predecessor)
        self.target.chmod(0o500)
        with patch.object(installer, "INSTALLED_V5_PREDECESSOR_SHA256",
                          installer.digest(predecessor)):
            result = installer.install()
        self.assertEqual(result["state"], "UPGRADED")
        self.assertEqual(result["helper"]["sha256"], installer.SOURCE_SHA256)

    def test_source_hash_is_required(self):
        installer.SOURCE.write_bytes(b"tampered")
        with self.assertRaisesRegex(RuntimeError, "IDENTITY"):
            installer.install()
        self.assertFalse(self.target.exists())

    def test_resume_after_directory_creation_before_fsync(self):
        with patch.object(installer.os, "fsync", side_effect=OSError("interrupted")), \
                patch.object(installer.os, "write") as write, \
                self.assertRaisesRegex(OSError, "interrupted"):
            installer.main()
        write.assert_not_called()
        first_parent = installer.TARGET_BASE / "libexec"
        self.assertTrue(first_parent.is_dir())
        self.assertFalse(self.target.exists())

        result = installer.install()
        self.assertEqual(result["state"], "INSTALLED")
        self.assertEqual(result["helper"]["sha256"], installer.SOURCE_SHA256)
        self.assertTrue(self.target.is_file())

    def test_resume_after_interrupted_temporary_write(self):
        real_write = os.write
        reports: list[bytes] = []
        interrupted = False

        def interrupt_file_write(descriptor, value):
            nonlocal interrupted
            if descriptor == 1:
                reports.append(bytes(value))
                return len(value)
            if not interrupted:
                interrupted = True
                partial = bytes(value[:17])
                real_write(descriptor, partial)
                raise OSError("interrupted-before-publication")
            return real_write(descriptor, value)

        with patch.object(installer.os, "write", side_effect=interrupt_file_write), \
                self.assertRaisesRegex(OSError, "interrupted-before-publication"):
            installer.main()
        self.assertEqual(reports, [])
        self.assertFalse(self.target.exists())
        self.assertTrue(installer.TEMPORARY.exists())

        result = installer.install()
        self.assertEqual(result["state"], "INSTALLED")
        self.assertEqual(result["helper"]["sha256"], installer.SOURCE_SHA256)
        self.assertTrue(self.target.is_file())
        self.assertFalse(installer.TEMPORARY.exists())

    def test_resume_syncs_complete_temporary_before_atomic_publication(self):
        real_fsync = os.fsync
        interrupted = False

        def interrupt_before_temporary_fsync(descriptor):
            nonlocal interrupted
            current = os.fstat(descriptor)
            if (installer.TEMPORARY.exists() and
                    current.st_ino == installer.TEMPORARY.stat().st_ino and
                    not interrupted):
                interrupted = True
                raise OSError("interrupted-before-temporary-fsync")
            return real_fsync(descriptor)

        with patch.object(installer.os, "fsync", side_effect=interrupt_before_temporary_fsync), \
                self.assertRaisesRegex(OSError, "interrupted-before-temporary-fsync"):
            installer.install()
        self.assertTrue(interrupted)
        self.assertFalse(self.target.exists())
        self.assertEqual(installer.TEMPORARY.read_bytes(), installer.SOURCE.read_bytes())

        temporary_synced = False
        real_link = os.link

        def track_fsync(descriptor):
            nonlocal temporary_synced
            current = os.fstat(descriptor)
            if (installer.TEMPORARY.exists() and
                    current.st_ino == installer.TEMPORARY.stat().st_ino):
                temporary_synced = True
            return real_fsync(descriptor)

        def require_sync_before_link(source, destination, **kwargs):
            self.assertTrue(temporary_synced)
            return real_link(source, destination, **kwargs)

        with patch.object(installer.os, "fsync", side_effect=track_fsync), \
                patch.object(installer.os, "link", side_effect=require_sync_before_link):
            result = installer.install()
        self.assertEqual(result["state"], "INSTALLED")
        self.assertEqual(result["helper"]["sha256"], installer.SOURCE_SHA256)
        self.assertTrue(self.target.is_file())
        self.assertFalse(installer.TEMPORARY.exists())

    def test_resume_after_atomic_publication_before_temporary_unlink(self):
        installer.ensure_target_parent()
        source_raw = installer.SOURCE.read_bytes()
        installer.write_temporary(source_raw)
        os.link(installer.TEMPORARY, self.target, follow_symlinks=False)
        self.assertEqual(self.target.stat().st_nlink, 2)

        result = installer.install()
        self.assertEqual(result["state"], "RECOVERED")
        self.assertEqual(result["helper"]["sha256"], installer.SOURCE_SHA256)
        self.assertEqual(self.target.stat().st_nlink, 1)
        self.assertFalse(installer.TEMPORARY.exists())


class ExternalAdministrativeObserverInstaller(unittest.TestCase):
    def setUp(self):
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        base = temp / "usr-local"; base.mkdir(mode=0o755); base.chmod(0o755)
        custody = temp / "custody"; custody.mkdir(mode=0o700)
        installer_copy = custody / EXTERNAL_INSTALLER_PATH.name
        engine = custody / INSTALLER_PATH.name
        source = custody / "capacity-proc-observer.py"
        shutil.copyfile(EXTERNAL_INSTALLER_PATH, installer_copy)
        shutil.copyfile(INSTALLER_PATH, engine)
        shutil.copyfile(Path(__file__).resolve().parents[1] /
                        "capacity-proc-observer.py", source)
        for path in (installer_copy, engine, source):
            path.chmod(0o600)
        sudoers = temp / "sudoers"; sudoers.write_bytes(b"closed sudoers\n")
        sudoers.chmod(0o440)
        target = base / "libexec/re7online/capacity-proc-observer.py"
        target.parent.mkdir(parents=True, mode=0o755)
        (base / "libexec").chmod(0o755); target.parent.chmod(0o755)
        predecessor = (Path(__file__).resolve().parents[1] /
                       "capacity-proc-observer-builder-a838bd33.py").read_bytes()
        target.write_bytes(predecessor); target.chmod(0o500)
        self.enterContext(patch.multiple(
            external_installer, INSTALLER=installer_copy, ENGINE=engine,
            ENGINE_SHA256=external_installer.digest(engine.read_bytes()), SOURCE=source,
            SOURCE_SHA256=external_installer.digest(source.read_bytes()),
            PREDECESSOR_SHA256=external_installer.digest(predecessor), TARGET_BASE=base,
            TARGET=target,
            TEMPORARY=target.with_name(
                ".capacity-proc-observer.py.external-administrative.installing"),
            SUDOERS=sudoers,
            SUDOERS_SHA256=external_installer.digest(sudoers.read_bytes()),
            ROOT_UID=os.getuid(), ROOT_GID=os.getgid()))
        self.target = target
        self.engine = engine
        self.sudoers = sudoers
        self.predecessor = predecessor

    def restore_predecessor(self):
        self.target.chmod(0o600)
        self.target.write_bytes(self.predecessor)
        self.target.chmod(0o500)

    def test_versioned_bindings_match_repository_bytes(self):
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(
            external_installer.ENGINE_SHA256,
            external_installer.digest((root / INSTALLER_PATH.name).read_bytes()))
        self.assertEqual(
            external_installer.SOURCE_SHA256,
            external_installer.digest((root / "capacity-proc-observer.py").read_bytes()))
        self.assertEqual(
            external_installer.PREDECESSOR_SHA256,
            external_installer.digest(
                (root / "capacity-proc-observer-builder-a838bd33.py").read_bytes()))

    def test_authenticated_predecessor_upgrades_and_recovers(self):
        previous_inode = self.target.stat().st_ino
        first = external_installer.install()
        self.assertEqual(first["state"], "UPGRADED")
        self.assertEqual(first["kind"],
                         "EXTERNAL_ADMINISTRATIVE_PROC_OBSERVER_INSTALLATION")
        self.assertEqual(first["previous"]["sha256"],
                         external_installer.PREDECESSOR_SHA256)
        self.assertEqual(first["helper"]["sha256"],
                         external_installer.SOURCE_SHA256)
        self.assertNotEqual(first["helper"]["inode"], previous_inode)
        self.assertFalse(first["sudoersChanged"])
        self.assertEqual(first["sudoers"]["sha256"],
                         external_installer.SUDOERS_SHA256)
        second = external_installer.install()
        self.assertEqual(second["state"], "RECOVERED")
        self.assertEqual(second["helper"]["inode"], first["helper"]["inode"])

    def test_foreign_predecessor_engine_and_sudoers_are_denied(self):
        self.target.chmod(0o600); self.target.write_bytes(b"foreign\n"); self.target.chmod(0o500)
        with self.assertRaisesRegex(RuntimeError, "IDENTITY"):
            external_installer.install()
        self.restore_predecessor()
        self.engine.write_bytes(b"tampered engine\n")
        with self.assertRaisesRegex(RuntimeError, "IDENTITY"):
            external_installer.install()
        shutil.copyfile(INSTALLER_PATH, self.engine); self.engine.chmod(0o600)
        self.sudoers.chmod(0o600); self.sudoers.write_bytes(b"changed sudoers\n")
        self.sudoers.chmod(0o440)
        with self.assertRaisesRegex(RuntimeError, "IDENTITY"):
            external_installer.install()


if __name__ == "__main__":
    unittest.main()
