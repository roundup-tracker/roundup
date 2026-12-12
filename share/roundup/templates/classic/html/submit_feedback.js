"use strict"
/* Add a handler that provides feedback to the user when they
   submit a form. This handler:

     - disables the submit button
     - changes the button text/label
     - adds a spinner before the button

   It applies to forms without an onSubmit handler or that use the
   submit_once() handler. If the submit_once handler is used, it is
   removed from the form. Forms using other onSubmit handlers are
   not disturbed.
*/
   
/* Store to get access to data elements on this tag */
let current_script = document.currentScript

function form_submit_handler(event) {
  let submitter = event.submitter;

  /* If form is submitted by javascript not a button: return */
  if (submitter === null) {return;}
  
  if (submitter.hasAttribute('data-is_submitting')) {
    alert("Your request is being processed.\nPlease be patient.");
    event.preventDefault();
    return;
  }
  
  /* save input/button text; replace text; disable button;
     enable spinner using data attribute */
  let original_value = ""
  if (submitter.tagName == "BUTTON") {
    /* If button has HTML content, it won't survive the reset as
       we store innerText not innerHTML for safety.

       Hopefully the page will reload and reset will not fire.
       
       Also use innerText even though translation is considered safe.
       If translation does have html, it is escaped by innerText. */
    original_value = submitter.innerText
    submitter.innerText = get_sending_translation(submitter);
  } else {
    original_value = submitter.value;
    submitter.value = get_sending_translation(submitter);
  }

  submitter.setAttribute('disabled', null);
  submitter.setAttribute('data-is_submitting', null);

  /* Capture original label value and submitter in closure. */
  function reset () {
    submitter.removeAttribute('data-is_submitting');
    submitter.removeAttribute('disabled');
    if (submitter.tagName == "BUTTON") {
      submitter.innerText = original_value;
    } else {
      submitter.value = original_value;
    }
  }

  /* Force clear after 10 seconds: handles case where server is hung
     and user wants to retry, or some submit event js validation error
     fired but did not reset submit button. Allows user to try to
     recover. */

  window.setTimeout(reset, 10000);
}

function get_sending_translation(submitter) {
  /* pull translation from:

     - the submitting button/input's data-sending_translation attribute
     - the script's html data-sending_translation attribute
     - the string substituted if the file is expandfile processed
     - or use "Sending..."
  */

  if (submitter.hasAttribute('data-sending_translation')) {
    return submitter.dataset.sending_translation;
  }
  
  if (current_script.hasAttribute('data-sending_translation')) {
    return current_script.dataset.sending_translation;
  }

  /* the sending token is replace by roundup's utils.expandfile() */
  let translation = "%(sending)s"

  /* Check to make sure that the translation has been substituted
     before we return it.
  */
  percent = String.fromCharCode(37)
  if (translation && translation !== percent + "(sending)s") {
    return translation
  }

  return "Sending..."
}

function add_form_submit_handler() {
  let form_selectors = [ 'form[onsubmit="return submit_once()"]',
		         'form:not([onsubmit])' ]

  for (let form_selector of form_selectors) {
    let all_submitonce_forms = document.querySelectorAll(form_selector);

    all_submitonce_forms.forEach(
      (form) => {
	form.addEventListener("submit", form_submit_handler);
	form.removeAttribute('onsubmit');
      }
    )
  }
}

/* Run after page is loaded. This file is usually loaded in the head
   so no we have to wait for forms to load. */
window.addEventListener('load', add_form_submit_handler);
