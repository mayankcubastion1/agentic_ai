import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  vus: 10,
  duration: '30s',
  thresholds: {
    http_req_duration: ['p(95)<5000'],
  },
};

const BASE = __ENV.SSC_BASE_URL || 'http://localhost:8080';

export default function () {
  const payload = JSON.stringify({
    message: 'What is the CGL 2026 application fee?',
    channel: 'web',
  });
  const res = http.post(`${BASE}/v1/chat`, payload, {
    headers: { 'Content-Type': 'application/json' },
  });
  check(res, {
    'status 200': (r) => r.status === 200,
    'has answer': (r) => (r.json('answer') || '').length > 0,
  });
  sleep(1);
}
