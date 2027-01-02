"""AWS 대신 답하는 가짜. 켜면 진짜 서버 대신 이 컨테이너에서 stack.yaml의 명령을 돌린다."""

import json, os, re, shutil, subprocess, sys, time  # noqa: E401
from datetime import UTC, datetime
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(os.environ["FAKE"])
STACK, S3 = ROOT / "stack.json", ROOT / "s3"
args = sys.argv[1:]
with (ROOT / "calls.log").open("a") as log:
    log.write(" ".join(args)[:300].replace("\n", " ") + "\n")
opt = {a: args[i + 1] for i, a in enumerate(args[:-1]) if a.startswith("--")}
stack = json.loads(STACK.read_text()) if STACK.is_file() else None


def out(text): print(text); sys.exit()
def fail(text): print(text, file=sys.stderr); sys.exit(254)
def save(value): STACK.write_text(json.dumps(value))
def place(url): return S3 / url.removeprefix("s3://") if url.startswith("s3://") else Path(url)
def alive(): return bool(stack) and stack.get("state") == "running"


match args[:2]:
    case ["service-quotas", _]: out(os.environ.get("FAKE_QUOTA", "8.0"))
    case ["ssm", _]: out("ami-0fake")
    case ["ec2", "describe-images"]: out("75" if "VolumeSize" in opt["--query"] else "/dev/sda1")
    case ["ec2", "describe-vpcs"]: out("vpc-1")
    case ["ec2", "describe-instance-type-offerings"]: out("ap-northeast-2a\tap-northeast-2c")
    case ["ec2", "describe-subnets"]:
        if "ap-northeast-2a,ap-northeast-2c" not in " ".join(args): fail("가용 영역이 잘못 넘어왔다")
        out("subnet-a\tsubnet-c")
    case ["ec2", "describe-instances"]:
        if "--filters" in opt: out("i-1\tg6.2xlarge" if alive() or os.environ.get("FAKE_BUSY") else "")
        out("None" if os.environ.get("FAKE_FORGOT") else f"{stack['state']}\t{stack['launched']}")
    case ["ec2", "terminate-instances"]:
        if os.environ.get("FAKE_FORGOT"): sys.exit("InvalidInstanceID.NotFound")
        subprocess.run(["pkill", "-f", "gpu.sh on-gpu"]); save(stack | {"state": "terminated"}); out("")
    case ["ec2", "wait"]: out("")
    case ["cloudformation", "deploy"]:
        given = dict(a.split("=", 1) for a in args if re.match(r"[A-Z]\w+=", a))
        text = Path(opt["--template-file"]).read_text("utf-8")
        wanted = set(re.findall(r"^  (\w+):", text.split("Parameters:")[1].split("Resources:")[0], re.M))
        if wanted != set(given): fail(f"넘긴 값이 다르다 {wanted ^ set(given)}")
        # 범위를 벗어난 숫자는 진짜 CloudFormation처럼 아무것도 만들기 전에 거절한다
        for name, low, high in re.findall(r"^  (\w+):\n(?:    .*\n)*?    MinValue: (\d+)\n    MaxValue: (\d+)\n", text, re.M):
            if int(given[name]) < int(low): fail(f"Parameter '{name}' must be a number not less than {low}")
            if int(given[name]) > int(high): fail(f"Parameter '{name}' must be a number not greater than {high}")
        if given["SubnetId"] == os.environ.get("FAKE_FULL"):
            save({"status": "ROLLBACK_COMPLETE"}); fail("Failed to create")
        bucket = S3 / "files-1"; bucket.mkdir(parents=True)
        save({"status": "CREATE_COMPLETE", "state": "running", "given": given,
              "launched": datetime.now(UTC).isoformat()})
        # stack.yaml의 UserData를 그대로 꺼내 돌린다. 끄는 명령만 기록으로 바꾼다
        boot = text.split("Fn::Base64: !Sub |\n")[1].split("\n  # 서버 안의")[0]
        boot = re.sub(r"^ {10}", "", boot, flags=re.M)
        for name, value in {"Minutes": given["Minutes"], "Files": "files-1", "AWS::Region": "ap-northeast-2"}.items():
            boot = boot.replace(f"${{{name}}}", value)
        boot = boot.replace("export HOME=/root PATH=", f"export HOME=/root PATH={os.environ['BIN']}:").replace("sleep 10", "sleep 1")
        (ROOT / "boot.sh").write_text(boot)
        subprocess.Popen(["bash", ROOT / "boot.sh"], stdout=(ROOT / "boot.log").open("w"), stderr=subprocess.STDOUT, start_new_session=True)
        out("Successfully created")
    case ["cloudformation", "describe-stacks"]:
        if not stack: fail("does not exist")
        if "StackStatus" in opt["--query"]: out(stack["status"])
        if "state" not in stack: out("None")
        out("files-1" if "Bucket" in opt["--query"] else "i-1")
    case ["cloudformation", "describe-stack-events"]:
        if not stack: fail("does not exist")
        out("Gpu\tWe currently do not have sufficient g6.2xlarge capacity")
    case ["cloudformation", "delete-stack"]:
        left = [p for p in S3.rglob("*") if p.is_file()]
        if left: fail(f"버킷이 비지 않았다 {left}")
        if alive(): fail("서버가 켜진 채로 지운다")
        STACK.unlink(); shutil.rmtree(S3, ignore_errors=True); out("")
    case ["cloudformation", "wait"]: out("")
    case ["s3", "ls"]:
        path = place(args[2]); sys.exit(0 if path.exists() else 1)
    case ["s3", "cp"]:
        source, target = args[2], args[3]
        if source == "-":
            path = place(target); path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(sys.stdin.buffer.read())
        elif target == "-":
            if not place(source).is_file(): fail("404")
            sys.stdout.buffer.write(place(source).read_bytes())
        else:
            place(target).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(place(source), place(target))
        sys.exit()
    case ["s3", "rm"]:
        shutil.rmtree(place(args[2])); place(args[2]).mkdir(); sys.exit()
    case ["s3", "sync"]:
        source, target = place(args[2]), place(args[3])
        rules = [(a, args[i + 1]) for i, a in enumerate(args) if a in ("--include", "--exclude")]
        for path in [p for p in source.rglob("*") if p.is_file()]:
            name, keep = path.relative_to(source).as_posix(), True
            for kind, pattern in rules:
                if fnmatch(name, pattern): keep = kind == "--include"
            if keep:
                (target / name).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(path, target / name)
        sys.exit()
fail(f"모르는 명령: {args}")
