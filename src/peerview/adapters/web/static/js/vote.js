// "A statement and a vote" (ADR 0036) is ticked for the person when the work is code: when
// they choose a file that is not a document or a video, or "Code" as the kind of work. Once
// they tick or untick the box themselves, it is left alone. What the box shows is what is sent.
const DOCUMENT =
  /\.(pdf|txt|text|md|markdown|rst|tex|rtf|adoc|org|docx?|odt|pptx?|xlsx?|mp4|m4v|webm|avi|mov|mkv|wmv|flv|mpe?g)$/i;
document.addEventListener("change", (event) => {
  const box = event.target.closest("form")?.querySelector("input[data-vote-for-code]");
  if (!box) return;
  if (event.target === box) {
    box.dataset.chosen = "1";
  } else if (box.dataset.chosen) {
    return;
  } else if (event.target.matches('input[type="file"][name="file"]')) {
    const name = event.target.files[0]?.name || "";
    box.checked = name !== "" && !DOCUMENT.test(name);
  } else if (event.target.matches('select[name="artifact_type"]')) {
    box.checked = event.target.value === "code";
  }
});
