"""Fault injection around actual AutoCAD orchestration, with a fake document collection."""
from pathlib import Path
from types import SimpleNamespace
import sys
from unittest import TestCase
from unittest.mock import Mock, patch

from omnicad import backend
from test_v12 import temp


class CAD:
    def __init__(self, root, fail, late_cleanup_failure=False):
        self.failure = RuntimeError("injected " + fail)
        self.fail = fail
        self.late_cleanup_failure = late_cleanup_failure
        self.events = []
        self.documents = [Document(self, root / "user.dwg")]
        self.original = self.documents[0]
        self.Documents = self

    def step(self, operation):
        self.events.append(operation)
        if operation == self.fail:
            raise self.failure

    def Open(self, path, _read_only):
        path = Path(path)
        doc = Document(self, path)
        self.documents.append(doc)
        # AutoCAD can complete Open before the caller receives a failure.
        self.step("open:" + path.name)
        return doc

    @property
    def ActiveDocument(self):
        return self.original

    @property
    def Count(self):
        return len(self.documents)

    def Item(self, index):
        return self.documents[index]


class Document:
    def __init__(self, cad, path):
        self.cad = cad
        self.FullName = str(path)
        self.Plot = self

    @property
    def ModelSpace(self):
        if Path(self.FullName).name == "drawing.dwg":
            self.cad.step("modelspace")
        return SimpleNamespace(Count=4)

    @property
    def ReadOnly(self):
        self.cad.step("read-only")
        return False

    def SaveAs(self, path, _version):
        path = Path(path)
        path.write_bytes(b"saved")
        self.FullName = str(path)
        self.cad.step("save:" + path.name)

    def Close(self, _save):
        name = Path(self.FullName).name
        self.cad.step("close:" + name)
        if self.cad.late_cleanup_failure:
            raise OSError("injected cleanup failure")
        self.cad.documents.remove(self)

    def PlotToFile(self, path, _device):
        path = Path(path)
        path.write_bytes(b"%PDF-test")
        self.cad.step("plot:" + path.name)
        return True

    def GetVariable(self, _name):
        return 3

    def Activate(self):
        self.cad.step("activate:" + Path(self.FullName).name)

    def SetVariable(self, _name, _value):
        pass


class Lifecycle(TestCase):
    def test_non_mm_dimension_sample_uses_verified_text_position_and_restores(self):
        class Dim:
            ObjectName="AcDbRotatedDimension"
            Handle="A4"
            values=[]
            @property
            def TextPosition(self):
                return self.values[-1] if self.values else (2.,3.,0.)
            @TextPosition.setter
            def TextPosition(self,value):
                self.values.append(value)
            Move=Mock(side_effect=AssertionError("dimension bounding box may be recomputed"))
        dim=Dim()
        model=SimpleNamespace(Count=1,Item=lambda _:dim)
        pick=Mock(Count=1)
        doc=SimpleNamespace(SelectionSets=Mock(),ModelSpace=model)
        doc.SelectionSets.Add.return_value=pick
        modules={"pythoncom":SimpleNamespace(VT_ARRAY=1,VT_DISPATCH=2,VT_R8=4),
                 "win32com.client":SimpleNamespace(VARIANT=lambda _,value:value)}
        with patch.dict(sys.modules,modules):
            self.assertEqual(backend.edit_samples(doc,unit_mm=1000.),{"AcDbRotatedDimension":"A4"})
        self.assertEqual(dim.values,[(2.0005,3.,0.),(2.,3.,0.)])
        dim.Move.assert_not_called()
        pick.Delete.assert_called_once()

    def exercise(self, failure, operation="publish", cleanup_error=False):
        with temp() as t:
            root = Path(t).resolve()
            src = root / "seed.dxf"
            src.write_bytes(b"original")
            out = root / "out"
            cad = CAD(root, failure, cleanup_error)
            host = SimpleNamespace(report=lambda: {})

            def layout(*_):
                cad.step("layout")
                return "A1"

            def identity(*_):
                cad.step("identity")
                return host

            def edits(*_, **_kwargs):
                cad.step("edits")
                return {"AcDbLine": "1"}

            with patch.object(backend, "connect", return_value=cad), \
                    patch.object(backend, "layout_to_pdf", side_effect=layout), \
                    patch.object(backend, "session_identity", side_effect=identity), \
                    patch.object(backend, "edit_samples", side_effect=edits), \
                    patch("omnicad.pdfquality.repair_plot"):
                with self.assertRaises(RuntimeError) as raised:
                    adapter = backend.AutoCAD()
                    if operation == "publish":
                        adapter.publish(src, out, {"size_mm": [841, 594]}, verify_native=True)
                    else:
                        adapter.readback(src, out)
            self.assertIs(raised.exception, cad.failure)
            self.assertIn(cad.original, cad.documents)
            self.assertNotIn("close:user.dwg", cad.events)
            if failure != "close:drawing.dwg" and not cleanup_error:
                self.assertEqual(cad.documents, [cad.original])
            for action in cad.events:
                if action.startswith(("save:", "plot:")):
                    self.assertEqual(cad.events.count(action), 1)
                    self.assertTrue((out / action.split(":", 1)[1]).exists())
            self.assertEqual(src.read_bytes(), b"original")

    def test_publish_failure_matrix(self):
        for failure in ("layout", "save:drawing.dwg", "open:drawing.dwg", "modelspace", "read-only",
                        "identity", "plot:raw-plot.pdf", "edits", "plot:independent.pdf",
                        "save:readback.dxf", "close:drawing.dwg"):
            with self.subTest(failure=failure):
                self.exercise(failure)

    def test_readback_save_failure(self):
        self.exercise("save:readback.dxf", operation="readback")

    def test_cleanup_failure_preserves_main_exception(self):
        self.exercise("layout", cleanup_error=True)
