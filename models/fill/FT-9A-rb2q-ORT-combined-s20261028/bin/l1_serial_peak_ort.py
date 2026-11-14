#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FT-9A ORT 重嵌 · L1 串行峰值实测（承 l1_serial_peak_mnn.py 口径换引擎）。

口径（承主编排 2026-10-16 裁定）：串行换载取 VmHWM 峰值，非相加；两件不同时驻留，
峰值＝max(填卡峰值, 判等峰值)。ORT 形两件都是单进程进程内嵌（GenAI Model／
InferenceSession 直接在 Python 进程里，无工人子进程），读树（父＋子之和）与旧法兼容。
门线 ≤400 MiB 不动（现役 MNN 形 314-323 MiB 记档对照）。
红线：不改判据、不自造数；量不到就报「量不到」；不杀任何非本脚本起的进程。
"""
import json
import os
import signal
import subprocess
import sys
import time
import urllib.request

GATE_MIB = 400.0


def vmhwm_mib(pid):
    try:
        with open("/proc/%d/status" % pid, encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return None


def child_pids(pid):
    out = []
    try:
        for d in os.listdir("/proc"):
            if not d.isdigit():
                continue
            try:
                with open("/proc/%s/stat" % d, encoding="utf-8") as f:
                    ppid = int(f.read().rsplit(")", 1)[1].split()[1])
                if ppid == pid:
                    out.append(int(d))
            except (OSError, IndexError, ValueError):
                continue
    except OSError:
        pass
    return out


def wait_ready(url, timeout_s=180):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            urllib.request.urlopen(url, timeout=3).read()
            return time.time() - t0
        except Exception:
            time.sleep(0.5)
    return None


def post(url, payload, timeout_s=240):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body,
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=timeout_s).read().decode("utf-8"))


DRAFTER_PROMPT = (
    "[drafter卡]\n命题（只问验收）：\n节点：N-0001\n内容：首页打开要快\n\n"
    "answer 的固定 JSON 结构（三槽＋可选 note，逐槽照填）：\n"
    "{\"criterion\": \"测X，断言Y\", \"command\": \"...\", \"expected\": 0}\n\n请照该 JSON 结构作答：")
PREFILTER_PAIRS = [("数据导出", "导出数据"), ("数据导出", "库存盘点"), ("导出数据", "数据导出")]


def stop(proc):
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        proc.terminate()
    try:
        proc.wait(timeout=20)
    except Exception:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            proc.kill()
        try:
            proc.wait(timeout=10)
        except Exception:
            pass
    time.sleep(1)


def tree_vmhwm(pid):
    self_m = vmhwm_mib(pid)
    kid_ms = [vmhwm_mib(k) for k in child_pids(pid)]
    return {"parent_vmhwm_mib": self_m,
            "child_vmhwm_mib": kid_ms,
            "tree_vmhwm_mib": round((self_m or 0) + sum(x or 0 for x in kid_ms), 1)}


def measure_fill(pkg, py, port, reps=2):
    peaks = []
    for _ in range(reps):
        p = subprocess.Popen(
            [py, os.path.join(pkg, "wiring", "fill_ort_server.py"),
             "--port", str(port), "--host", "127.0.0.1"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)
        try:
            ready = wait_ready("http://127.0.0.1:%d/health" % port)
            if ready is None:
                peaks.append({"error": "填卡面 180s 未就绪"}); continue
            out = post("http://127.0.0.1:%d/completion" % port,
                       {"prompt": DRAFTER_PROMPT, "max_tokens": 180})
            r = tree_vmhwm(p.pid)
            r.update({"ready_s": round(ready, 3),
                      "n_gen_tokens": out.get("n_gen_tokens"),
                      "content_nonempty": bool((out.get("content") or "").strip())})
            peaks.append(r)
        finally:
            stop(p)
    return peaks


def measure_judge(pkg, py, port, reps=2):
    peaks = []
    env = dict(os.environ, OMP_NUM_THREADS="2", MKL_NUM_THREADS="2",
               OPENBLAS_NUM_THREADS="2")
    for _ in range(reps):
        p = subprocess.Popen(
            [py, os.path.join(pkg, "wiring", "judge_onnx_ft9.py"),
             "--mode", "serve", "--port", str(port), "--host", "127.0.0.1"],
            cwd=os.path.join(pkg, "wiring"),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env,
            start_new_session=True)
        try:
            ready = wait_ready("http://127.0.0.1:%d/healthz" % port, timeout_s=120)
            if ready is None:
                peaks.append({"error": "判等面 120s 未就绪"}); continue
            verdicts = [post("http://127.0.0.1:%d/prefilter" % port,
                             {"premise": a, "hypothesis": b})["verdict"]
                        for a, b in PREFILTER_PAIRS]
            r = tree_vmhwm(p.pid)
            r.update({"ready_s": round(ready, 3), "verdicts": verdicts})
            peaks.append(r)
        finally:
            stop(p)
    return peaks


def main():
    pkg = os.path.abspath(sys.argv[1])
    py = os.path.abspath(sys.argv[2])
    out_path = sys.argv[3]
    out = {"tag": "FT-9A-ORT",
           "caliber": "串行换载 VmHWM 峰值（非相加）；两件不同时驻留，取 max",
           "caliber_note": "ORT 形两件皆单进程进程内嵌（无工人子进程），树峰值＝父（子表留空亦兼容旧读法）",
           "gate_mib": GATE_MIB, "pkg": pkg, "interpreter": py}

    print("== 填卡件（GenAI int4）部署形峰值 ==", flush=True)
    out["fill"] = measure_fill(pkg, py, 8249)
    for r in out["fill"]:
        print("   %s" % json.dumps(r, ensure_ascii=False), flush=True)

    print("== 判等件（C7 ORT 进程内嵌）部署形峰值 ==", flush=True)
    out["judge"] = measure_judge(pkg, py, 8250)
    for r in out["judge"]:
        print("   %s" % json.dumps(r, ensure_ascii=False), flush=True)

    def peak(rows):
        vals = [r["tree_vmhwm_mib"] for r in rows if "tree_vmhwm_mib" in r]
        return max(vals) if vals else None

    f_pk, j_pk = peak(out["fill"]), peak(out["judge"])
    if f_pk is None or j_pk is None:
        out["serial_peak_mib"] = None
        out["verdict"] = "量不到"
    else:
        out["fill_peak_mib"] = f_pk
        out["judge_peak_mib"] = j_pk
        out["serial_peak_mib"] = round(max(f_pk, j_pk), 1)
        out["verdict"] = "pass" if max(f_pk, j_pk) <= GATE_MIB else "FAIL"
    out["gate_pass"] = (out.get("verdict") == "pass")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    json.dump(out, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print("填卡峰 %.1f MiB ／ 判等峰 %.1f MiB ／ 串行 max %s MiB（线 %.0f）→ %s"
          % (f_pk or -1, j_pk or -1, out["serial_peak_mib"], GATE_MIB, out["verdict"]))
    return 0 if out.get("gate_pass") else 1


if __name__ == "__main__":
    sys.exit(main())
