'use strict';
// Original fixture v1. Only the transition rules below define the game.
const transitions = {
  dark: { charge: 'charged', wait: 'dark', activate: 'dark', reset: 'dark' },
  charged: { charge: 'charged', wait: 'dark', activate: 'open', reset: 'dark' },
  open: { charge: 'open', wait: 'open', activate: 'open', reset: 'dark' }
};
let state = 'dark';
let history = [];
const labels = { dark: '未充能', charged: '已充能', open: '门已打开' };
function act(event) {
  const before = state;
  state = transitions[state][event];
  history.push({ step: history.length + 1, event, before, after: state });
  document.getElementById('gate').dataset.state = state;
  document.getElementById('state-label').textContent = labels[state];
  document.getElementById('feedback').textContent = state === 'open' ? '通路已打开。重置后可以检验另一个序列。' : state === 'charged' ? '能量已积聚。下一步会发生什么？' : '通路仍然关闭。';
  document.getElementById('state-json').textContent = JSON.stringify({ state, steps: history.length, history }, null, 2);
}
for (const event of ['charge', 'wait', 'activate', 'reset']) {
  document.getElementById(event).addEventListener('click', () => act(event));
}
document.getElementById('download').addEventListener('click', () => {
  const record = { fixture: 'echo-gate-v1', recorded_at: new Date().toISOString(), state, steps: history.length, history };
  const url = URL.createObjectURL(new Blob([JSON.stringify(record, null, 2)], { type: 'application/json' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'echo-gate-observations.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
