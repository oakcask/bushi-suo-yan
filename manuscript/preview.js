const chapter = document.querySelector("#chapter");
const toggle = document.querySelector("#mode");
const pager = document.querySelector("#pager");
const next = document.querySelector("#next");
const prev = document.querySelector("#prev");
const count = pager.querySelector("output");
const vertical = () => chapter.classList.contains("vertical");
let page = 0;
let pages = 1;
const noteTarget = () => chapter.querySelector("aside:target, p a:target");
let anchor = noteTarget() || chapter.firstElementChild;
let horizontalPosition;

function showPage(index) {
  page = Math.max(0, Math.min(index, pages - 1));
  chapter.scrollLeft = -page * chapter.clientWidth;
  count.value = `${page + 1} / ${pages}`;
  prev.disabled = page === 0;
  next.disabled = page === pages - 1;
  const target = noteTarget();
  if (target && pageOf(target) === page) anchor = target;
  else anchor = page === pages - 1 && page > 0 ? chapter.lastElementChild : firstVisible();
}

function firstVisible() {
  const bounds = chapter.getBoundingClientRect();
  return Array.from(chapter.children).find(node => {
    const rect = node.getBoundingClientRect();
    return vertical() ? rect.right <= bounds.right + 0.5 && rect.right > bounds.left
                      : rect.bottom > bounds.top;
  }) || document.elementFromPoint(bounds.right - 10, bounds.top + 50)?.closest("p, aside") || chapter.firstElementChild;
}

function pageOf(node) {
  const offset = chapter.getBoundingClientRect().right - node.getBoundingClientRect().right;
  return Math.floor(Math.round(offset - chapter.scrollLeft) / chapter.clientWidth);
}

function paginate() {
  if (!vertical() || !chapter.clientWidth) return;
  // Blank space after the last column lets the final page start at the right edge.
  chapter.style.removeProperty("--tail");
  const width = chapter.clientWidth;
  const length = chapter.scrollWidth;
  pages = Math.ceil(length / width);
  chapter.style.setProperty("--tail", `${pages * width - length}px`);
  showPage(pageOf(anchor));
}

function setVertical(enabled) {
  chapter.classList.toggle("vertical", enabled);
  chapter.classList.toggle("paged", enabled);
  toggle.textContent = enabled ? "横書きにする" : "縦書きにする";
  pager.hidden = !enabled;
  if (enabled) paginate();
  else {
    anchor.scrollIntoView({ block: "start", inline: "nearest" });
    horizontalPosition = chapter.scrollTop;
  }
}

let initial = true;
try {
  initial = localStorage.getItem("writingMode") !== "horizontal";
} catch {}
setVertical(initial);
new ResizeObserver(paginate).observe(chapter);
document.fonts.ready.then(paginate);

toggle.addEventListener("click", () => {
  if (!vertical() && chapter.scrollTop !== horizontalPosition) anchor = firstVisible();
  setVertical(!vertical());
  try {
    localStorage.setItem("writingMode", vertical() ? "vertical" : "horizontal");
  } catch {}
});

next.onclick = () => showPage(page + 1);
prev.onclick = () => showPage(page - 1);
document.addEventListener("keydown", event => {
  if (!vertical() || event.ctrlKey || event.altKey || event.metaKey) return;
  const keys = { ArrowLeft: page + 1, PageDown: page + 1, ArrowRight: page - 1,
                 PageUp: page - 1, Home: 0, End: pages - 1 };
  if (!Object.hasOwn(keys, event.key)) return;
  event.preventDefault();
  showPage(keys[event.key]);
});

// Treat a trackpad gesture and its momentum as one page turn.
let wheelEnd;
chapter.addEventListener("wheel", event => {
  if (!vertical() || event.ctrlKey) return;
  event.preventDefault();
  const delta = Math.abs(event.deltaX) > Math.abs(event.deltaY) ? -event.deltaX : event.deltaY;
  if (!wheelEnd && delta) showPage(page + Math.sign(delta));
  clearTimeout(wheelEnd);
  wheelEnd = setTimeout(() => { wheelEnd = null; }, 160);
}, { passive: false });

let touch;
chapter.addEventListener("touchstart", event => {
  touch = event.touches.length === 1 ? event.touches[0] : null;
}, { passive: true });
chapter.addEventListener("touchend", event => {
  if (!vertical() || !touch) return;
  const dx = event.changedTouches[0].clientX - touch.clientX;
  const dy = event.changedTouches[0].clientY - touch.clientY;
  touch = null;
  if (Math.abs(dx) > Math.max(35, Math.abs(dy))) showPage(page + Math.sign(dx));
});

// A fragment can point to either a chapter note or its inline reference.
window.addEventListener("hashchange", () => {
  const target = noteTarget();
  if (!target) return;
  if (vertical()) showPage(pageOf(target));
  else horizontalPosition = chapter.scrollTop;
  anchor = target;
});

// Native scrolling (including focus and browser search) can stop between pages.
chapter.addEventListener("scroll", () => {
  if (!vertical() || Math.abs(chapter.scrollLeft + page * chapter.clientWidth) < 1) return;
  const target = noteTarget();
  const bounds = chapter.getBoundingClientRect();
  const rect = target?.getBoundingClientRect();
  if (rect && rect.right > bounds.left && rect.left < bounds.right) showPage(pageOf(target));
  else showPage(Math.round(-chapter.scrollLeft / chapter.clientWidth));
});
