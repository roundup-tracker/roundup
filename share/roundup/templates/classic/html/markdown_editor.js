/* Checkbox to replace a textarea with a markdown editor with preview.

   Attributes of the checkbox:
     data-markdown-for    id of the textarea
     data-markdown-type   name of the form field for the type of the message

   Messages are plain text unless the checkbox is checked. The label with
   the checkbox is hidden in the template, as it needs JavaScript.
*/
(function () {
  'use strict';

  function button(name, action, label, title) {
    return { name: name, action: action, icon: label, title: title,
             className: 'markdown-button-' + name };
  }

  function createEditor(textarea) {
    return new EasyMDE({
      element: textarea,
      // these would be loaded from a CDN
      autoDownloadFontAwesome: false,
      spellChecker: false,
      status: false,
      minHeight: '12em',
      sideBySideFullscreen: false,
      renderingConfig: {
        singleLineBreaks: true,
        // The note can be set with a link (issue1?@note=...), so the
        // preview must not trust it.
        sanitizerFunction: function (html) {
          return DOMPurify.sanitize(html);
        }
      },
      toolbar: [
        button('bold', EasyMDE.toggleBold, '<b>B</b>', 'Bold'),
        button('italic', EasyMDE.toggleItalic, '<i>I</i>', 'Italic'),
        button('heading', EasyMDE.toggleHeadingSmaller, 'H', 'Heading'),
        '|',
        button('quote', EasyMDE.toggleBlockquote, '&gt;', 'Quote'),
        button('unordered-list', EasyMDE.toggleUnorderedList, '&bull;',
               'List'),
        button('ordered-list', EasyMDE.toggleOrderedList, '1.',
               'Numbered list'),
        button('code', EasyMDE.toggleCodeBlock, '&lt;/&gt;', 'Code'),
        button('link', EasyMDE.drawLink, 'Link', 'Link'),
        button('table', EasyMDE.drawTable, 'Table', 'Table'),
        '|',
        // the editor disables all buttons but these in the preview
        { name: 'preview', action: EasyMDE.togglePreview, icon: 'Preview',
          title: 'Preview', className: 'markdown-button-preview',
          noDisable: true },
        { name: 'side-by-side', action: EasyMDE.toggleSideBySide,
          icon: 'Side by side', title: 'Preview next to the text',
          className: 'markdown-button-side-by-side', noDisable: true },
        { name: 'fullscreen', action: EasyMDE.toggleFullScreen,
          icon: 'Full screen', title: 'Full screen',
          className: 'markdown-button-fullscreen', noDisable: true }
      ]
    });
  }

  function setup(checkbox) {
    var textarea = document.getElementById(checkbox.dataset.markdownFor);
    var editor = null;
    var type = document.createElement('input');
    type.type = 'hidden';
    type.name = checkbox.dataset.markdownType;
    type.value = 'text/markdown';

    // the user can change the size of the editor
    var resizeObserver = new ResizeObserver(function () {
      if (editor) {
        editor.codemirror.refresh();
      }
    });

    function update() {
      if (checkbox.checked && !editor) {
        editor = createEditor(textarea);
        resizeObserver.observe(editor.codemirror.getWrapperElement());
        textarea.form.appendChild(type);
      } else if (!checkbox.checked && editor) {
        resizeObserver.disconnect();
        // keeps the text
        editor.toTextArea();
        editor = null;
        type.remove();
      }
    }

    checkbox.addEventListener('change', function () {
      update();
      if (editor) {
        editor.codemirror.focus();
      } else {
        textarea.focus();
      }
    });
    checkbox.closest('label').hidden = false;
    update();
  }

  // the scripts are loaded with defer, the document is complete
  if (window.EasyMDE && window.DOMPurify) {
    document.querySelectorAll('input[data-markdown-for]')
      .forEach(setup);
  }
})();
