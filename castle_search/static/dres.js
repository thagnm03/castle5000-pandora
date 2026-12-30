const panel = document.getElementById('dres');
const refresh = document.getElementById('refresh-task');
const taskName = document.getElementById('task-name');
const answerForm = document.getElementById('answer');
const verdict = document.getElementById('verdict');
let current = null;
let busy = false;

function showTask(task) {
  current = task;
  taskName.textContent = task ? task.name : 'Chưa có câu hỏi';
  document.getElementById('results').classList.toggle('kis', task?.mode === 'KIS');
  answerForm.hidden = task?.mode !== 'QA';
  answerForm.reset();
}

async function request(path, options) {
  const response = await fetch('/api/dres/' + path, { cache: 'no-store', ...options });
  const data = await response.json();
  if (!response.ok) {
    throw new Error(typeof data.detail === 'string' ? data.detail : 'Kiểm tra lại thông tin câu trả lời.');
  }
  return data;
}

function showError(error) {
  verdict.textContent = error.message;
  verdict.classList.add('error');
}

refresh.addEventListener('click', async () => {
  if (busy) return;
  refresh.disabled = true;
  showTask(null);
  verdict.classList.remove('error');
  verdict.textContent = 'Đang đọc đề…';
  try {
    showTask(await request('task'));
    verdict.textContent = '';
  } catch (error) {
    showError(error);
  } finally {
    refresh.disabled = false;
  }
});

async function submit(answer, label) {
  if (!current || busy) return;
  if (!window.confirm(`Gửi “${label}” cho câu ${current.name} trên DRES? Trả lời sai có thể bị trừ điểm.`)) return;
  busy = true;
  refresh.disabled = true;
  verdict.classList.remove('error');
  verdict.textContent = 'Đang gửi…';
  try {
    const data = await request('submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-DRES-Confirm': 'yes' },
      body: JSON.stringify({ task: current.task, mode: current.mode, ...answer }),
    });
    const message = { CORRECT: 'Đúng', WRONG: 'Sai' }[data.verdict] ?? 'Đang chờ chấm';
    verdict.textContent = `${current.name} – ${label}. ${message}.`;
  } catch (error) {
    showError(error);
  } finally {
    showTask(null);
    taskName.textContent = 'Cập nhật đề trước lần gửi tiếp theo.';
    busy = false;
    refresh.disabled = false;
    verdict.scrollIntoView({ block: 'nearest' });
  }
}

export function imageButton(image) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'submit-image secondary';
  button.textContent = 'Gửi ảnh lên DRES';
  button.addEventListener('click', () => submit({ media_id: image.media_id }, image.filename));
  return button;
}

answerForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const text = answerForm.elements.answer.value.trim();
  if (text) submit({ text }, text);
});

request('status').then(({ enabled }) => { panel.hidden = !enabled; }).catch(() => {
  panel.hidden = true;
});
