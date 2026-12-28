"""Test extension markdown_messages.py of the classic template."""
import importlib.util
import os
import unittest

import pytest

from roundup.cgi.templating import StringHTMLProperty

pytest.importorskip('markdown2')
pytest.importorskip('nh3')

path = os.path.join(os.path.dirname(__file__), '..', 'share', 'roundup',
                    'templates', 'classic', 'extensions',
                    'markdown_messages.py')
spec = importlib.util.spec_from_file_location('markdown_messages', path)
ext = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ext)


class Value(StringHTMLProperty):
    """Property without a database, all issues exist"""
    def __init__(self, value, view_ok=True):
        self._value = value
        self._view_ok = view_ok
        self._ = lambda s: s

    def is_view_ok(self):
        return self._view_ok

    def _hyper_repl_item(self, match, replacement):
        return replacement % {'item': match.group('item'),
                              'cls': match.group('class').lower(),
                              'itemid': match.group('id'),
                              'fragment': ''}


class Msg:
    id = '1'

    def __init__(self, content, type='text/markdown', view_ok=True):
        self.content = Value(content, view_ok)
        self.type = Value(type)


def render(*args, view=None, **kwargs):
    return ext.render_message(Msg(*args, **kwargs), view)


class MarkdownMessagesTest(unittest.TestCase):

    def test_markdown(self):
        html = render('## Title\n\nText:\n- a\n- b\n\n| x | y |\n|---|---|\n'
                      '| 1 | 2 |\n\n~~old~~')
        for part in ('<h2>Title</h2>', '<li>a</li>', '<td>1</td>',
                     '<s>old</s>'):
            self.assertIn(part, html)

    def test_line_breaks(self):
        self.assertRegex(render('one\ntwo'), r'one<br ?/?>\s*two')
        self.assertRegex(render('one\r\ntwo'), r'one<br ?/?>\s*two')
        html = render('- a\n- b\n\n| x |\n|---|\n| 1 |\n\n'
                      '```\nc\nd\n```')
        self.assertNotIn('<br', html)

    def test_plain_is_unchanged(self):
        for type in ('text/plain', None):
            self.assertEqual(render('# a *b* <i>', type),
                             '<pre># a *b* &lt;i&gt;</pre>')

    def test_view_overrides_type(self):
        self.assertIn('<h1>a</h1>',
                      render('# a', 'text/plain', view='markdown'))
        self.assertEqual(render('# a', view='plain'), '<pre># a</pre>')
        self.assertIn('<h1>a</h1>', render('# a', view='other'))

    def test_links(self):
        html = render('see issue1, `issue2`, [issue3](issue3) and '
                      'http://example.com/?a=1&b=2\n\n```\nissue4\n```')
        self.assertIn('<a href="issue1">issue1</a>', html)
        self.assertIn('<code>issue2</code>', html)
        self.assertEqual(html.count('href="issue3"'), 1)
        self.assertIn('href="http://example.com/?a=1&amp;b=2"', html)
        self.assertNotIn('issue4"', html)

    def test_unsafe(self):
        html = render('<script>alert(1)</script> <img src=x onerror=a()>\n\n'
                      '[x](javascript:alert(1)) ![x](javascript:alert(1)) '
                      '![a"onerror="alert(1)](x) [x](data:text/html,x)')
        for part in ('<script', 'href="javascript', 'src="javascript',
                     'href="data', ' onerror="', '<img src=x'):
            self.assertNotIn(part, html)

    def test_no_permission(self):
        self.assertEqual(render('# secret', view_ok=False),
                         '<pre>[hidden]</pre>')

    def test_failure_shows_plain_text(self):
        original = ext.markdown_to_html
        ext.markdown_to_html = lambda *args: 1 / 0
        try:
            self.assertEqual(render('# a'), '<pre># a</pre>')
        finally:
            ext.markdown_to_html = original
