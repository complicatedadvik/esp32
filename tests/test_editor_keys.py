"""Real keystrokes through Tk (event_generate) - the Linux/X11 quirks listed in the 3.3.1 changelog stay fixed."""
import unittest
from helpers import eg, needs_display, pump, ctrl


@needs_display
class EditorKeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = eg().App()
        cls.app.geometry("1100x700+0+0")
        pump(cls.app, 200)

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()

    def fresh(self, content):
        tab = self.app.new_tab(content)
        pump(self.app, 50)
        t = tab.text
        t.focus_force()
        t.mark_set("insert", "1.0")
        return tab, t

    def test_ctrl_a_selects_everything_not_line_start(self):
        tab, t = self.fresh("alpha\nbeta\ngamma")
        t.mark_set("insert", "2.2")
        ctrl(t, "a")
        self.assertEqual(t.tag_ranges("sel") and str(t.tag_ranges("sel")[0]), "1.0")
        self.assertEqual(t.get("sel.first", "sel.last"), "alpha\nbeta\ngamma")

    def test_paste_replaces_selection(self):
        tab, t = self.fresh("old old old")
        self.app.clipboard_clear()
        self.app.clipboard_append("NEW")
        ctrl(t, "a")
        ctrl(t, "v")
        self.assertEqual(t.get("1.0", "end-1c"), "NEW")

    def test_one_undo_after_select_all_paste_restores_original_not_empty(self):
        tab, t = self.fresh("keep me")
        t.edit_reset()
        self.app.clipboard_clear()
        self.app.clipboard_append("pasted text")
        ctrl(t, "a")
        ctrl(t, "v")
        self.assertEqual(t.get("1.0", "end-1c"), "pasted text")
        ctrl(t, "z")
        self.assertEqual(t.get("1.0", "end-1c"), "keep me")

    def test_redo_with_ctrl_y_and_ctrl_shift_z(self):
        tab, t = self.fresh("x")
        t.edit_reset()
        t.insert("end", "yz")
        t.edit_separator()
        ctrl(t, "z")
        self.assertEqual(t.get("1.0", "end-1c"), "x")
        ctrl(t, "y")
        self.assertEqual(t.get("1.0", "end-1c"), "xyz")
        ctrl(t, "z")
        ctrl(t, "z", shift=True)
        self.assertEqual(t.get("1.0", "end-1c"), "xyz")

    def test_move_line_is_one_undo_step(self):
        tab, t = self.fresh("one\ntwo\nthree")
        t.edit_reset()
        t.mark_set("insert", "2.0")
        tab.move_line(1)
        self.assertEqual(t.get("1.0", "end-1c"), "one\nthree\ntwo")
        ctrl(t, "z")
        self.assertEqual(t.get("1.0", "end-1c"), "one\ntwo\nthree")

    def test_replace_all_is_one_undo_step(self):
        tab, t = self.fresh("cat cat cat")
        t.edit_reset()
        tab.replace_all("cat", "dog")
        self.assertEqual(t.get("1.0", "end-1c"), "dog dog dog")
        ctrl(t, "z")
        self.assertEqual(t.get("1.0", "end-1c"), "cat cat cat")

    def test_auto_indent_after_colon(self):
        tab, t = self.fresh("def f():")
        tab.set_lang("x.py")             # an untitled tab is plain text (see AUDIT.md: untitled Python sample is not highlighted)
        t.mark_set("insert", "end-1c")
        t.event_generate("<Return>")
        t.update()
        self.assertTrue(t.get("2.0", "2.end").startswith("    "))

    def test_typed_text_is_inserted(self):
        tab, t = self.fresh("")
        for ch in "hi":
            t.event_generate("<KeyPress>", keysym=ch)
        t.update()
        self.assertEqual(t.get("1.0", "end-1c"), "hi")


if __name__ == "__main__":
    unittest.main()
