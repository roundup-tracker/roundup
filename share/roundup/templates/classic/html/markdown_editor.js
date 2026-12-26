/* Replace textareas that have a data-markdown-type attribute with a
   markdown editor with preview.

   The value of the attribute is the name of the form field for the type
   of the message. It is added here and not in the template: without
   JavaScript the message is entered and stored as plain text.
*/
(function () {
  'use strict';

  function button(name, action, label, title) {
    return { name: name, action: action, icon: label, title: title,
             className: 'markdown-button-' + name };
  }

  function setup(textarea) {
    var type = document.createElement('input');
    type.type = 'hidden';
    type.name = textarea.dataset.markdownType;
    type.value = 'text/markdown';

    new EasyMDE({
      element: textarea,
      // these would be loaded from a CDN
      autoDownloadFontAwesome: false,
      spellChecker: false,
      status: false,
      minHeight: '12em',
      sideBySideFullscreen: false,
      renderingConfig: {
        singleLineBreaks: textarea.dataset.markdownBreaks === 'yes',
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
    textarea.form.appendChild(type);
  }

  // the scripts are loaded with defer, the document is complete
  if (window.EasyMDE && window.DOMPurify) {
    document.querySelectorAll('textarea[data-markdown-type]')
      .forEach(setup);
  }
})();
