// The round form in a group call (ADR 0040): show the number that fits who reviews (works
// per member, or reviews per submission) and the allocation rules that fit it. Without this
// script both numbers show and the server says which rule fits.
function fit(fieldset, changed = false) {
  const form = fieldset.closest("form");
  const who = fieldset.querySelector('input[name="group_reviews"]:checked')?.value || "alone";
  for (const part of form.querySelectorAll("[data-when]")) part.hidden = part.dataset.when !== who;
  const select = form.querySelector('select[name="strategy"]');
  if (!select) return;
  for (const option of select.options) {
    option.disabled = !["both", who].includes(option.dataset.fits || "both");
  }
  // When the organizer changes who reviews, take that choice's own rule; on a form that
  // opens with a rule already chosen, keep it unless it no longer fits.
  if (changed || select.selectedOptions[0]?.disabled) {
    const options = [...select.options];
    const own = options.find((option) => option.dataset.fits === who);
    const first = own || options.find((option) => !option.disabled);
    if (first) first.selected = true;
  }
}

function fitAll() {
  for (const fieldset of document.querySelectorAll("[data-who-reviews]")) fit(fieldset);
}

document.addEventListener("change", (event) => {
  const fieldset = event.target.closest?.("[data-who-reviews]");
  if (fieldset && event.target.name === "group_reviews") fit(fieldset, true);
});
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", fitAll);
else fitAll();
document.addEventListener("htmx:afterSettle", fitAll);
