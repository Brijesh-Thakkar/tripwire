// Sends payments at a fixed arrival rate (PERF-1): k6 starts each one on time, even while older
// ones still wait. tests/load/payments.py writes what it reads, and tests/load/check.py reads what
// it writes: one line for each answer.
import { SharedArray } from "k6/data";
import exec from "k6/execution";
import http from "k6/http";

const URL = `${__ENV.API_URL}/api/v1/decisions`; // compose.yaml sets the address
const SIGNS = "abcdefghijklmnopqrstuvwxyz234567";
const plan = JSON.parse(open("/load/plan.json"));
const payments = new SharedArray("payments", () => JSON.parse(open("/load/payments.json")));
const token = open("/run/secrets/api-service.token").trim();
const firsts = Object.fromEntries(plan.map((stage) => [stage.name, stage.first]));

export const options = {
  discardResponseBodies: false,
  summaryTrendStats: ["count", "med", "p(95)", "p(99)", "max"],
  scenarios: Object.fromEntries(
    plan.map((stage) => [
      stage.name,
      {
        executor: "constant-arrival-rate",
        rate: stage.rate,
        timeUnit: "1s",
        duration: `${stage.seconds}s`,
        startTime: `${stage.start}s`,
        preAllocatedVUs: stage.rate, // enough for answers that take a whole second
        gracefulStop: "4s",
      },
    ]),
  ),
};

function signs(round) {
  let text = "";
  for (let place = 0; place < 4; place += 1) {
    text = SIGNS[round % 32] + text;
    round = Math.floor(round / 32);
  }
  return text;
}

export default function decide() {
  const stage = exec.scenario.name;
  const number = firsts[stage] + exec.scenario.iterationInTest;
  const round = signs(Math.floor(number / payments.length));
  const body = payments[number % payments.length].replaceAll("~~~~", round);
  const { payment_id, card_id } = JSON.parse(body);
  const answer = http.post(URL, body, {
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    timeout: "2s",
  });
  const action = answer.status === 200 ? answer.json("action") : "";
  const took = answer.timings.duration.toFixed(2);
  console.log([stage, payment_id, card_id, answer.status, action, took].join(","));
}
