import importlib.util
import os
from contextlib import ExitStack, contextmanager
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile


def load_fix_wheel():
    # Stub auditwheel even when installed, so these tests need no external tools.
    modules = {name: ModuleType(name) for name in (
        "auditwheel", "auditwheel.wheeltools", "auditwheel.repair",
        "auditwheel.patcher",
    )}
    modules["auditwheel"].wheeltools = modules["auditwheel.wheeltools"]
    modules["auditwheel.wheeltools"].InWheel = Mock()
    modules["auditwheel.repair"].copylib = Mock()
    modules["auditwheel.patcher"].Patchelf = Mock()
    spec = importlib.util.spec_from_file_location(
        "fix_wheel", Path(__file__).with_name("fix-wheel.py")
    )
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


class FixWheelTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory()))
        old_cwd = Path.cwd()
        os.chdir(self.root)
        stack.callback(os.chdir, old_cwd)
        self.script = load_fix_wheel()
        self.output = self.root / "output"
        self.output.mkdir()
        self.script.WHEELS_DEST = str(self.output)
        Path("wheelhouse").mkdir()
        self.staged_data = self.root / "staged-data"
        self.staged_data.mkdir()
        (self.staged_data / "kernel.bc").write_bytes(b"staged kernel bytecode")
        self.repairs = []
        self.opened_wheels = []

        real_copytree = shutil.copytree

        def copy_staged_data(source, destination, *args, **kwargs):
            if source == "/deps/pocl-install/" + self.script.POCL_DATA_DEST:
                source = self.staged_data
            return real_copytree(source, destination, *args, **kwargs)

        self.copytree = stack.enter_context(patch.object(
            self.script.shutil, "copytree", side_effect=copy_staged_data
        ))
        stack.enter_context(patch.object(
            self.script.wheeltools, "InWheel", side_effect=self.in_wheel
        ))
        self.copylib = stack.enter_context(patch.object(
            self.script, "copylib", side_effect=self.copy_library
        ))
        stack.enter_context(patch.object(
            self.script, "check_output", return_value=b"original-soname.so\n"
        ))
        self.check_call = stack.enter_context(patch.object(
            self.script, "check_call", side_effect=self.run_command
        ))
        real_glob = self.script.glob

        def glob(pattern):
            if pattern.startswith(("/deps/licenses/", "/usr/local/include/")):
                return []
            return real_glob(pattern)

        stack.enter_context(patch.object(self.script, "glob", side_effect=glob))
        stack.enter_context(patch("builtins.print"))

    def make_wheel(self, name):
        path = Path("wheelhouse") / (name + ".whl")
        with ZipFile(path, "w") as wheel:
            wheel.writestr("package/__init__.py", "")
            if "pocl" in name:
                wheel.writestr(self.script.POCL_DATA_DEST + "/obsolete.bc", "old")
        return path

    @contextmanager
    def in_wheel(self, source, destination):
        self.assertIsInstance(source, Path)
        self.assertIsInstance(destination, Path)
        source, destination = source.resolve(), destination.resolve()
        self.opened_wheels.append(source)
        old_cwd = Path.cwd()
        with TemporaryDirectory() as directory:
            with ZipFile(source) as wheel:
                wheel.extractall(directory)
            os.chdir(directory)
            try:
                yield
                with ZipFile(destination, "w") as wheel:
                    for path in Path(".").rglob("*"):
                        if path.is_file():
                            wheel.write(path, path.as_posix())
            finally:
                os.chdir(old_cwd)

    def copy_library(self, source, destination, *, patcher):
        self.assertIsInstance(source, Path)
        self.assertIsInstance(destination, Path)
        soname = source.stem + "-hashed.so"
        path = destination / soname
        path.write_bytes(b"library")
        return soname, path

    def run_command(self, command):
        if command[0] != "auditwheel":
            return
        self.assertEqual(command[:2], ["auditwheel", "repair"])
        self.assertEqual(command[3], "-w")
        self.assertEqual(command[5:], ["--lib-sdir", "/.libs"])
        source = Path(command[2])
        output = Path(command[4])
        self.assertTrue(output.is_dir())
        self.assertEqual(list(output.iterdir()), [])
        destination = output / (source.stem + "-repaired.whl")
        self.repairs.append((source.resolve(), destination))
        shutil.copyfile(source, destination)

    def test_pocl_copies_staged_data_and_removes_old_data(self):
        self.make_wheel("pocl_one")
        self.script.fix_pocl()

        self.copytree.assert_called_once_with(
            "/deps/pocl-install/pocl_binary_distribution/.libs/share/pocl",
            self.script.POCL_DATA_DEST,
        )
        with ZipFile(self.output / "pocl_one-repaired.whl") as wheel:
            self.assertEqual(
                wheel.read(self.script.POCL_DATA_DEST + "/kernel.bc"),
                b"staged kernel bytecode",
            )
            self.assertNotIn(
                self.script.POCL_DATA_DEST + "/obsolete.bc", wheel.namelist()
            )

    def test_pocl_final_library_rpath_and_icd_name(self):
        self.make_wheel("pocl_one")
        self.script.fix_pocl()

        source, destination = self.copylib.call_args.args
        self.assertEqual(source, Path("/deps/pocl-install/pyopencl/.libs/libpocl.so"))
        self.assertEqual(destination, Path("pocl_binary_distribution/.libs"))
        self.check_call.assert_any_call([
            "patchelf", "--force-rpath", "--set-rpath", "$ORIGIN",
            destination / "libpocl-hashed.so",
        ])
        self.check_call.assert_any_call([
            "patchelf", "--force-rpath", "--set-rpath",
            "$ORIGIN/../../pocl_binary_distribution/.libs:$ORIGIN",
            "pocl_binary_distribution/.libs/libpocl-hashed.so",
        ])
        with ZipFile(self.output / "pocl_one-repaired.whl") as wheel:
            self.assertIn("pyopencl/.libs/libpocl-hashed.so", wheel.namelist())
            self.assertNotIn(
                "pocl_binary_distribution/.libs/libpocl-hashed.so", wheel.namelist()
            )
            self.assertEqual(wheel.read("pyopencl/.libs/pocl.icd"), b"libpocl-hashed.so")

    def test_oclgrind_keeps_source_paths_and_final_layout(self):
        self.make_wheel("oclgrind_one")
        self.script.fix_oclgrind()

        self.assertEqual(
            [call.args[:2] for call in self.copylib.call_args_list],
            [(Path("/usr/local/lib/lib" + lib + ".so"),
              Path("oclgrind_binary_distribution/.libs"))
             for lib in ("oclgrind", "oclgrind-rt-icd")],
        )
        self.check_call.assert_any_call([
            "patchelf", "--force-rpath", "--set-rpath",
            "$ORIGIN/../../oclgrind_binary_distribution/.libs:$ORIGIN",
            "oclgrind_binary_distribution/.libs/liboclgrind-rt-icd-hashed.so",
        ])
        with ZipFile(self.output / "oclgrind_one-repaired.whl") as wheel:
            self.assertIn("pyopencl/.libs/liboclgrind-rt-icd-hashed.so", wheel.namelist())
            self.assertIn(
                "oclgrind_binary_distribution/.libs/liboclgrind-hashed.so",
                wheel.namelist(),
            )
            self.assertNotIn(
                "oclgrind_binary_distribution/.libs/liboclgrind-rt-icd-hashed.so",
                wheel.namelist(),
            )
            self.assertEqual(
                wheel.read("pyopencl/.libs/oclgrind.icd"),
                b"liboclgrind-rt-icd-hashed.so",
            )

    def test_each_input_has_isolated_repair_output(self):
        names = ("pocl_one", "pocl_two", "oclgrind_one", "oclgrind_two")
        for name in names:
            self.make_wheel(name)
        self.make_wheel("unrelated")
        stale_dir = Path("wheelhouse_repaired")
        stale_dir.mkdir()
        stale = stale_dir / "pocl_stale.whl"
        stale.write_bytes(b"not a wheel")

        self.script.main()

        self.assertEqual(len(self.repairs), len(names))
        repair_dirs = [destination.parent for _, destination in self.repairs]
        self.assertEqual(len(set(repair_dirs)), len(names))
        self.assertTrue(all(not directory.exists() for directory in repair_dirs))
        self.assertEqual(
            self.opened_wheels,
            [path for pair in self.repairs for path in pair],
        )
        self.assertEqual(
            {path.name for path in self.output.iterdir()},
            {name + "-repaired.whl" for name in names},
        )
        self.assertEqual(stale.read_bytes(), b"not a wheel")


if __name__ == "__main__":
    unittest.main()
