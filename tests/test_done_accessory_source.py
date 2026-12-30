from pathlib import Path
import unittest

SOURCE = Path("runtime/ChatGPTDoneAccessory.m").read_text(encoding="utf-8")


class DoneAccessorySourceTests(unittest.TestCase):
    def test_targets_only_the_confirmed_composer_class(self):
        self.assertIn('NSClassFromString(@"ChatGPTMessageInputUI.MessageInputUITextView")', SOURCE)
        self.assertIn('[composerClass isSubclassOfClass: UITextView.class]', SOURCE)
        self.assertIn("no global fallback installed", SOURCE)

    def test_preserves_existing_accessory(self):
        self.assertIn("if (existing) return existing;", SOURCE)
        self.assertIn("GPTOriginalAccessoryGetter", SOURCE)

    def test_done_only_resigns_first_responder(self):
        self.assertIn("[responder resignFirstResponder]", SOURCE)
        self.assertNotIn("sendMessage", SOURCE)
        self.assertNotIn("insertText:", SOURCE)
        self.assertNotIn("deleteBackward", SOURCE)

    def test_toolbar_is_cached_per_responder_and_proxy_is_weak(self):
        self.assertIn("objc_getAssociatedObject(self, &GPTDoneToolbarKey)", SOURCE)
        self.assertIn("objc_setAssociatedObject(self, &GPTDoneToolbarKey, toolbar", SOURCE)
        self.assertIn("@property (nonatomic, weak) UIResponder *responder;", SOURCE)

    def test_no_global_return_key_or_responder_swizzle(self):
        self.assertNotIn("returnKeyType", SOURCE)
        self.assertNotIn("UIResponder.class", SOURCE)
        self.assertNotIn("UITextView.class, selector", SOURCE)


if __name__ == "__main__":
    unittest.main()
