"""Show messages of type text/markdown as formatted text.

Adds two functions for templates:

  utils.render_message(msg)         HTML for the content of a message
  utils.message_is_markdown(msg)    True if it is rendered as markdown

Only messages with the type text/markdown are rendered. All others are
displayed as plain text in a <pre>, as before. Pass 'markdown' or 'plain'
as second argument to override the type of the message.

Requires the Python modules markdown2 and nh3. Without them all messages
are displayed as plain text. Code is highlighted if Pygments is installed.
"""
import logging
import re

try:
    import markdown2
    import nh3
except ImportError:
    markdown2 = nh3 = None

logger = logging.getLogger('roundup.extension')

_extras = ['cuddled-lists', 'fenced-code-blocks', 'strike', 'tables',
           'task_list']

_tags = {
    'a', 'blockquote', 'br', 'code', 'del', 'div', 'em', 'h1', 'h2', 'h3',
    'h4', 'h5', 'h6', 'hr', 'img', 'input', 'li', 'ol', 'p', 'pre', 's',
    'span', 'strong', 'table', 'tbody', 'td', 'th', 'thead', 'tr', 'ul',
}

# Raw HTML in a message is escaped before, so class and style can only
# be set by markdown2 and Pygments.
_attributes = {
    'a': {'href', 'title'},
    'code': {'class'},
    'div': {'class'},
    'img': {'alt', 'src', 'title'},
    'input': {'checked', 'class', 'disabled', 'type'},
    'ol': {'start'},
    'span': {'class'},
    'td': {'style'},
    'th': {'style'},
}

_url_schemes = {'ftp', 'http', 'https', 'mailto'}

_html_tag = re.compile(r'(<(?:[^>"]|"[^"]*")*>)')
_tag_name = re.compile(r'<(/?)(a|code|pre)\b')


def _hyperlink(html, prop):
    """Link designators, URLs and email addresses like hyperlinked() does,
    but leave code and existing links alone.
    """
    result = []
    depth = 0
    for part in _html_tag.split(html):
        if part.startswith('<'):
            tag = _tag_name.match(part)
            if tag:
                depth += -1 if tag.group(1) else 1
        elif not depth:
            part = prop.hyper_re.sub(prop._hyper_repl, part)
        result.append(part)
    return ''.join(result)


def markdown_to_html(text, break_on_newline=False):
    """Convert markdown to HTML that is safe to include in a page."""
    extras = list(_extras)
    if break_on_newline:
        extras.append('break-on-newline')
    html = markdown2.markdown(text, safe_mode='escape', extras=extras)
    return nh3.clean(html, tags=_tags, attributes=_attributes,
                     url_schemes=_url_schemes,
                     filter_style_properties={'text-align'},
                     link_rel='nofollow noopener')


def message_is_markdown(msg, view=None):
    if not markdown2:
        return False
    if view in ('markdown', 'plain'):
        return view == 'markdown'
    return msg.type.plain() == 'text/markdown'


def render_message(self, msg, view=None):
    content = msg.content
    if content.is_view_ok() and message_is_markdown(msg, view):
        try:
            html = markdown_to_html(
                content.plain(),
                self.client.db.config['MARKDOWN_BREAK_ON_NEWLINE'])
            return '<div class="markdown">%s</div>' % _hyperlink(html,
                                                                 content)
        except Exception:
            logger.exception('Unable to render msg%s as markdown', msg.id)
    return '<pre>%s</pre>' % content.hyperlinked()


def init(instance):
    instance.registerUtil('message_is_markdown', message_is_markdown)
    instance.registerUtilMethod('render_message', render_message)
