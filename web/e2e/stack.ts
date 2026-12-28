// 브라우저 시험이 쓰는 서비스. 평소 개발용(trendfit)과 다른 프로젝트 이름과 포트를 쓰고,
// 끝나면 자기 컨테이너와 볼륨만 지운다
import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

process.env.WEB_PORT ??= "5273";
process.env.SERVER_PORT ??= "8273";
process.env.DB_PORT ??= "5473";

export const baseURL = `http://localhost:${process.env.WEB_PORT}`;

const root = fileURLToPath(new URL("../..", import.meta.url));

export function compose(...args: string[]) {
  return execFileSync(
    "docker",
    [
      "compose",
      ...["-p", "trendfit-e2e"],
      ...["-f", "compose.yaml", "-f", "web/e2e/compose.yaml"],
      ...args,
    ],
    { cwd: root, encoding: "utf8", stdio: ["ignore", "pipe", "inherit"] },
  );
}

/** 서버 컨테이너에서 파이썬 모듈 하나를 돌린다. 배치와 시연 명령이다 */
export function run(module: string, ...env: string[]) {
  return compose(
    ...["exec", "-T", ...env.flatMap((name) => ["-e", name])],
    ...["server", "uv", "run", "--no-sync", "python", "-m", module],
  );
}

function down() {
  mkdirSync(`${root}web/test-results`, { recursive: true });
  writeFileSync(
    `${root}web/test-results/compose.log`,
    compose("logs", "--no-color"),
  );
  compose("down", "-v");
}

export default function setup() {
  compose("down", "-v");
  try {
    compose("up", "-d", "--build", "--wait", "--wait-timeout", "600");
    // 값은 명령줄에 싣지 않고 환경 변수로만 넘긴다. 돌릴 때마다 새로 만든다
    process.env.DEMO_A_PASSWORD = randomUUID();
    process.env.DEMO_B_PASSWORD = randomUUID();
    run("app.demo_accounts", "DEMO_A_PASSWORD", "DEMO_B_PASSWORD");
    run("app.search.index");
  } catch (error) {
    down();
    throw error;
  }
  return down;
}
