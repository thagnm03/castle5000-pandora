import { imageButton } from './dres.js';

const form = document.getElementById('search');
const status = document.getElementById('status');
const results = document.getElementById('results');
const button = document.getElementById('submit');
const previewButton = document.getElementById('preview');
const details = form.querySelector('details');
const planPanel = document.getElementById('plan');
const planFields = document.getElementById('plan-fields');
const editPlan = document.getElementById('edit-plan');
let shownPlan = null;

const routeNames = { semantic: 'SigLIP2', hour: 'lọc theo giờ', temporal: 'thứ tự khung', spatial: 'OWLv2 và tọa độ' };
const relationNames = { left_of: 'bên trái', right_of: 'bên phải', above: 'phía trên', below: 'phía dưới', overlaps: 'chồng lấn' };

for (let hour = 8; hour <= 20; hour += 1) {
  form.elements.hour.add(new Option(`${String(hour).padStart(2, '0')}h`, hour));
}

function renderResult(result, plan) {
  const item = document.createElement('li');
  const preview = document.createElement('a');
  preview.className = 'preview';
  preview.href = `/media/${result.image.media_id}`;
  const image = document.createElement('img');
  image.alt = result.image.filename;
  image.loading = 'lazy';
  image.addEventListener('load', () => preview.classList.add('loaded'));
  image.src = `${preview.href}?thumbnail=true`;
  image.addEventListener('error', () => { image.src = preview.href; }, { once: true });
  preview.append(image);
  if (result.spatial_evidence) {
    for (const region of [result.spatial_evidence.subject, result.spatial_evidence.object]) {
      const box = document.createElement('span');
      const [x, y, w, h] = region.bbox;
      Object.assign(box.style, { left: `${x * 100}%`, top: `${y * 100}%`, width: `${w * 100}%`, height: `${h * 100}%` });
      preview.append(box);
    }
  }
  const caption = document.createElement('div');
  caption.className = 'caption';
  const filename = document.createElement('strong');
  filename.textContent = result.image.filename;
  caption.append(filename);
  if (result.temporal_evidence) {
    const link = document.createElement('a');
    const gap = Math.abs(result.image.number - result.temporal_evidence.number);
    link.href = `/media/${result.temporal_evidence.media_id}`;
    link.textContent = `Manh mối · ${result.temporal_evidence.filename} · Δ ${gap} số khung`;
    caption.append(link);
  }
  if (result.spatial_evidence && plan.spatial) {
    const labels = document.createElement('small');
    labels.textContent = `Viền liền · ${plan.spatial.subject} · Viền đứt · ${plan.spatial.object}`;
    caption.append(labels);
  }
  caption.append(imageButton(result.image));
  item.append(preview, caption);
  return item;
}

function readRequest() {
  const fields = new FormData(form);
  const value = (name) => fields.get(name).trim();
  const request = { max_gap: Number(value('max_gap')), parse_text: fields.has('parse_text') };
  if (value('text')) request.text = value('text');
  if (value('hour')) request.hour = Number(value('hour'));
  if (value('clue')) request.temporal = { direction: value('direction'), clue: value('clue') };
  const subject = value('subject');
  const object = value('object');
  if (Boolean(subject) !== Boolean(object)) {
    throw new Error('Nhập cả hai vật thể để kiểm tra quan hệ không gian.');
  }
  if (subject) request.spatial = { subject, relation: value('relation'), object };
  return request;
}

function renderPlan(plan, routes) {
  function field(label, value) {
    const term = document.createElement('dt');
    const description = document.createElement('dd');
    term.textContent = label;
    description.textContent = value;
    planFields.append(term, description);
  }
  planFields.replaceChildren();
  if (plan.target) field('Mô tả', plan.target);
  if (plan.hour !== null) field('Nhóm giờ', `${String(plan.hour).padStart(2, '0')}h`);
  if (plan.temporal) field('Ảnh đích', `${plan.temporal.direction === 'after' ? 'Sau' : 'Trước'} manh mối “${plan.temporal.clue}”`);
  if (plan.spatial) field('Quan hệ', `${plan.spatial.subject} ${relationNames[plan.spatial.relation]} ${plan.spatial.object}`);
  field('Luồng tìm', routes.map((route) => routeNames[route]).join(' · '));
  shownPlan = plan;
  planPanel.hidden = false;
}

editPlan.addEventListener('click', () => {
  if (!shownPlan) return;
  const { target, hour, temporal, spatial } = shownPlan;
  form.elements.text.value = target ?? '';
  form.elements.hour.value = hour ?? '';
  form.elements.clue.value = temporal?.clue ?? '';
  form.elements.direction.value = temporal?.direction ?? 'after';
  form.elements.subject.value = spatial?.subject ?? '';
  form.elements.object.value = spatial?.object ?? '';
  form.elements.relation.value = spatial?.relation ?? 'left_of';
  form.elements.parse_text.checked = false;
  details.open = true;
  form.elements.text.focus();
});

form.addEventListener('input', () => {
  planPanel.hidden = true;
});

async function execute(previewOnly) {
  status.classList.remove('error');
  if (!previewOnly) results.replaceChildren();
  planPanel.hidden = true;
  button.disabled = true;
  previewButton.disabled = true;
  status.textContent = previewOnly ? 'Đang tách điều kiện…' : 'Đang tìm ảnh…';
  try {
    const response = await fetch(previewOnly ? '/api/plan' : '/api/search', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(readRequest()),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(typeof data.detail === 'string' ? data.detail : 'Dữ liệu tìm kiếm chưa hợp lệ.');
    }
    renderPlan(data.plan, data.routes);
    if (previewOnly) {
      status.textContent = '';
      return;
    }
    status.textContent = data.matches
      ? `Hiển thị ${data.results.length}/${data.matches} ảnh phù hợp trong ${data.candidates} ứng viên.`
      : 'Không tìm thấy ảnh phù hợp với các điều kiện.';
    results.replaceChildren(...data.results.map((result) => renderResult(result, data.plan)));
  } catch (error) {
    status.textContent = error.message;
    status.classList.add('error');
  } finally {
    button.disabled = false;
    previewButton.disabled = false;
  }
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  execute(false);
});
previewButton.addEventListener('click', () => {
  if (form.reportValidity()) execute(true);
});
