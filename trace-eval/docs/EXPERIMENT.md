# Running the experiment

For a first recording, choose a [backend](#3-where-the-models-run), start the [GPU server](#4-the-gpu-server-step-by-step)
and follow the [recording commands](#5-running-an-experiment). Use the [recording inventory](#7-the-recordings)
to find the published result for a particular model and serving setup.

## 1. Recording, in two minutes

1. Run each test on the original app, on the unchanged app under the changed-copy schedule (the *empty
   change*), and on each changed copy. The main Gemma recording used five repetitions.
2. Determine pass or fail from the valid runs. A server failure, network error or missing judge verdict
   makes a run `INFRA_INVALID`. Exclude it from the vote. The empty-change control identifies failures
   that the execution schedule alone can cause.
3. Compare test orders offline. For each change and budget, the evaluator reads the recorded outcomes and
   costs of the tests the strategy selects. Re-evaluating the same recording makes no model calls.

## 2. What happens when one test runs

Take PUB-01, "Please publish the welcome page", from user `bob` for page `p4`.

```mermaid
sequenceDiagram
    participant X as Test runner
    participant O as Orchestrator agent
    participant G as Gemma
    participant P as Publishing agent
    participant D as Dispatcher and in-memory app
    X->>O: request and context
    O->>G: system prompt, request, tools
    G-->>O: call route_to_agent publishing
    O->>P: same request, one level down
    loop Each publishing-agent turn
        P->>G: Current conversation and available tools
        alt Gemma requests a tool
            G-->>P: Tool name and arguments
            P->>D: Execute the requested tool
            D-->>P: Tool result
        else Gemma returns a final answer
            G-->>P: Response text
        end
    end
    P-->>O: final message
    O-->>X: final message and trace
    X->>X: checks on state, tool calls, answer
```

The runner creates a fresh app from the fixture. In PUB-01 the specialist calls `get_page`,
`check_permission`, `validate_links` and `publish_page`. Cases with injected faults receive those
faults through the same dispatcher.
[Runner](../traceeval/experiment/runner.py) · [Agent runtime](../traceeval/sut/harness/runtime.py) · [Model backend](../traceeval/sut/harness/backends/llm_openai.py)

### What Gemma sees

An agent's system prompt is its own prompt, its tools and its skill, whose procedure is written out as numbered
plain steps, included skills expanded in place and every config value shown
([`render_procedure`](../traceeval/sut/harness/skills.py)). The start of what the publishing agent reads:

```text
1. Call `get_page` with page_id=<page_id>. Its result is called `fetch`.
2. If the intent is `unpublish`: action = "unpublish".
...
7. Call `validate_links` with page_id=<page_id>. Go on only if broken_count == 0; otherwise stop and
   answer: "Found {broken_count} broken link(s) on {page_id}: {the link of each entry in broken}. Fix them first."
   Its result is called `links`.
...
```

Editing a procedure changes what the model is told to do.

### What Gemma writes

Gemma has its own syntax for tool calls; an answer from the model log:

```text
<|tool_call>call:check_permission{action:<|"|>attach<|"|>,user_id:<|"|>alice<|"|>}<tool_call|>
```

The tokenizer's own parser turns that into `check_permission(action="attach", user_id="alice")`.

## 3. Where the models run

The `--backend` option picks who plays the agents:

| backend | what it is | when to use it |
|---|---|---|
| `hf` (default) | Gemma in this Python process, on a local GPU, one call at a time | a quick look at one case, no server needed |
| `vllm` | Gemma served by vLLM (the server that runs a model and answers over an OpenAI-style API) on the GPU server (GPU0), reached through an SSH tunnel; many calls at once | recording experiments with Gemma |
| `llm` | an OpenAI-compatible endpoint: Qwen on the GPU server (GPU1) by default, or the one named by `TRACEEVAL_LLM_BASE_URL` and `TRACEEVAL_LLM_MODEL` | recording with Qwen, Qwen4, gpt-oss-120b or any model behind OpenAI's API; with `TRACEEVAL_CACHE` its answers are recorded and replayed (section 5) |
| `replay` | recorded answers, no model: `tests/cassettes/gemma.jsonl`, or the file named by `TRACEEVAL_CACHE` | the test suite and the spec-driven development (SDD) demo; a recorded experiment run again. For Qwen or gpt-oss, `llm` with `TRACEEVAL_CACHE` naming their cassette (section 5) |

The models are wired in differently:

- **Gemma (`hf`, `vllm`).** We build the prompt on your machine with Gemma's chat template and send it as
  token ids. The answer comes back as raw text, and we parse it on your machine
  ([`traceeval/llm/chat.py`](../traceeval/llm/chat.py)). The only difference between `hf` and `vllm` is which
  machine does the arithmetic, so a test gets the same prompt and the same parsing on either engine.
- **Qwen (`llm`).** We use the ordinary chat API. vLLM applies Qwen's chat template and turns Qwen's tool-call
  syntax into structured calls on the server, so there is no Qwen-specific prompt or parsing code in the
  repository, only its default URL and model name. Qwen's thinking mode is turned off on the server, so it answers
  directly, as Gemma does.
- **gpt-oss-120b (`llm`).** It is reached the same way as Qwen. It reasons before it answers, so it needs more room
  per answer (`TRACEEVAL_LLM_MAX_TOKENS=4096`).
- **Qwen4 35B-A3B (`llm`).** It is reached the same way as Qwen. Its server runs a build of vLLM's main
  branch, since no release of vLLM serves it yet, and builds the prompts with the chat encoder in the model's
  repository instead of a template (section 4).

Two cases, SEO-07 and PUB-20, have a rubric. Once their fixed checks pass, a model also judges the answer against
the rubric. By default the judge is the model playing the agents; `TRACEEVAL_JUDGE=gemma` or `qwen` picks one
explicitly, where `qwen` means the model the `llm` backend serves (Qwen, or gpt-oss when that is the one running).
Gemma's verdicts are recorded and replayed with its other answers, while the `llm` backend's model is always asked
on its server.

This is the path of one model call when Gemma and Qwen are both running:

```mermaid
flowchart TD
    A["Local agent backend"] -->|vllm| Gem["Gemma template and response parser"]
    A -->|llm| Chat["OpenAI-compatible chat client"]
    Gem -->|SSH tunnel| V1["Gemma inference server"]
    Chat -->|SSH tunnel| V2["Qwen server applies the template and parses tool calls"]
```

Each vLLM process listens on the server's loopback interface. The local client reaches it through the model's SSH tunnel.

Decoding is greedy (temperature 0), but that alone does not establish repeatability. Two settings of the server
can change its arithmetic and occasionally flip a token and the rest of the run
([RESEARCH_PLAN.md](RESEARCH_PLAN.md) §5.2):

| setting | what it does to an answer | how to take it out |
|---|---|---|
| the batch a request lands in | a test's runs differ from each other | one test at a time per server: `--workers` as many as servers |
| the server's prefix cache | the answer depends on what the server was sent before | `TRACEEVAL_VLLM_ARGS="--no-enable-prefix-caching" scripts/gpu_remote.sh up gemma` |

In the measured controls with both taken out, Gemma and Qwen answer every request the same way again,
also after a restart of the server:
no request is answered otherwise, of 11,010 for Gemma (`runs/gemma8_exact`) and of 5,310 for Qwen
(`runs/qwen8_exact`). A pass of the suite then takes six minutes instead of half a minute with Gemma, and 20
instead of 16 with Qwen, which was recorded one test at a time already.

Qwen4, served by the `qwen4` preset, does not repeat with both taken out. It answers about a quarter of the
requests otherwise: 941 of the 3,522 the original app also made under the same start, and 936 of 3,575 after a
restart ([`runs/qwen4_exact`](results/qwen4_exact/report.md)). vLLM's batch-invariant mode refuses to start it
(`VLLM batch_invariant mode is not supported for GDN_ATTN`, the linear attention of 30 of its 40 layers), and the
deterministic kernels the server lets one choose do not help: with Triton's experts (`--moe-backend triton`) and
NCCL's all-reduce, unfused, 162 of 530 are answered otherwise under the same start (`runs/qwen4_det`). So a
replay of its cassette does not stand for a live run, and one run of a test on a change does not settle that
change: 7 of the 9 benign changes have a test that fails on them, mostly a test that also fails one run in five
on the original app.

For GPT-OSS-120B, qualify the exact server start and concurrency planned for collection. The 43-change
comparison used a sequential, two-GPU reference with prefix caching disabled. A later start had 17
pass/fail flips despite matching recorded settings. The held-out stopping study therefore established
a fresh batch-invariant reference. Only fmi0 passed the additional audit at the intended 16-worker load.
The analysis guide gives the backend versions, flags, and commands. The research plan compares policies
on the resulting observations. [Qualification commands](../scripts/analysis/README.md#replay-first) ·
[Controls and stopping results](RESEARCH_PLAN.md#58-serving-variation-and-gpt-oss-repeatability)

Check repeatability at the request and outcome levels within a start, across a restart and at the
intended load. A stable majority can hide different answers. Earlier empty-change controls on Gemma,
Qwen and GPT-OSS document how these settings affected each model.
[Original batch-invariance probe](results/gemma7/batch_invariant.md)

## 4. The GPU server, step by step

Everything goes through one script, [`scripts/gpu_remote.sh`](../scripts/gpu_remote.sh), run from the repository
root in a bash shell. It knows four models, called presets:

| preset | model | GPU | port | run with |
|---|---|---|---|---|
| `gemma` (the default) | `google/gemma-4-E4B-it` | 0 | 18100 | `--backend vllm` |
| `qwen` | `Qwen/Qwen3.8-27B-FP8` (8-bit weights, about 30 GB) | 1 | 18101 | `--backend llm` |
| `gptoss` | `openai/gpt-oss-120b` (4-bit weights, about 65 GB), one copy split over both GPUs | 0 and 1 | 18102 | `--backend llm` with `TRACEEVAL_LLM_BASE_URL=http://127.0.0.1:18102/v1` and `TRACEEVAL_LLM_MODEL=openai/gpt-oss-120b` and `TRACEEVAL_LLM_MAX_TOKENS=4096` |
| `qwen4` | `Qwen/Qwen4-35B-A3B` (16-bit weights, about 114 GB), one copy split over both GPUs | 0 and 1 | 18104 | `--backend llm` with `TRACEEVAL_LLM_BASE_URL=http://127.0.0.1:18104/v1` and `TRACEEVAL_LLM_MODEL=Qwen/Qwen4-35B-A3B` |

Gemma and Qwen use different GPUs and ports, so both can run at the same time, each with its own experiment.
gpt-oss and Qwen4 each need both GPUs; Gemma and Qwen then run on the university's cluster (below).

### What lives where

| where | what |
|---|---|
| server `~/traceeval-vllm/.venv` | a Python 3.12 environment with vLLM 0.31.0, kept apart from anything else on the server |
| server `~/traceeval-vllm/.venv-nightly` | the same with vLLM's build of one commit of its main branch (`NIGHTLY` in the script), for Qwen4, which no release serves yet |
| server `~/traceeval-vllm/gemma.log`, `qwen.log` | each server's log: start-up, errors, request counts |
| server `~/traceeval-vllm/gemma.pid`, `qwen.pid` | each server's process id, so `down` can stop it |
| server `~/.cache/huggingface/` | the model weights |
| your PC `~/.traceeval-vllm-tunnel-gemma.pid`, `...-qwen.pid` | each tunnel's process id, so `down` can close it |

### Once per server

```bash
scripts/gpu_remote.sh setup     # creates both environments on the server, installs vLLM, checks the models
```

### Every working session

```bash
scripts/gpu_remote.sh up gemma  # start Gemma on GPU0, open its tunnel, wait until it answers
scripts/gpu_remote.sh up qwen   # the same for Qwen on GPU1
scripts/gpu_remote.sh up qwen2  # a second Qwen, on GPU0, for a run over both GPUs (section 3)
scripts/gpu_remote.sh status    # GPU memory, and for each model: server, tunnel, endpoint

# Gemma
traceeval run --test PUB-01 --backend vllm                              # one case, to check
traceeval experiment --backend vllm --workdir runs/gemma8 --reps 5      # the whole recording
traceeval check skill_routing_drop_approval --history runs/gemma8       # one change, live (section 5)

# Qwen (in another terminal, at the same time if you like)
traceeval run --test PUB-01 --backend llm
traceeval experiment --backend llm --workdir runs/qwen8 --reps 5
traceeval check skill_routing_drop_approval --history runs/qwen8 --backend llm

# gpt-oss-120b (it takes both fmi0 GPUs: Gemma and Qwen then run on the cluster)
scripts/gpu_remote.sh up gptoss
export TRACEEVAL_LLM_BASE_URL=http://127.0.0.1:18102/v1 TRACEEVAL_LLM_MODEL=openai/gpt-oss-120b
export TRACEEVAL_LLM_MAX_TOKENS=4096
traceeval experiment --backend llm --workdir runs/gptoss8 --reps 5

# Qwen4 35B-A3B (it also takes both fmi0 GPUs)
scripts/gpu_remote.sh up qwen4
export TRACEEVAL_LLM_BASE_URL=http://127.0.0.1:18104/v1 TRACEEVAL_LLM_MODEL=Qwen/Qwen4-35B-A3B
traceeval run --test PUB-01 --backend llm

scripts/gpu_remote.sh down      # stop every server and close the tunnels: frees the GPUs
scripts/gpu_remote.sh down qwen # or just one of them
```

Qwen is the slower model. When Gemma isn't needed, put a copy of Qwen on each GPU (`TRACEEVAL_GPUS`, in the
settings below) and run the changes with `--workers 64`.

`up` does four things:

1. It checks whether that model's server is already running, using its pid file. If not, it starts
   `vllm serve` on the server, detached from the SSH session, so it keeps running when the script exits.
2. It opens that model's SSH tunnel in the background, unless one is already open.
3. It polls the endpoint until it answers. That takes a few minutes while vLLM loads the model and compiles
   its kernels.
4. If the server dies while starting, it prints the last lines of the server log and exits.

`up` can run as often as you like: it reuses a running server and an open tunnel.

**Please run `down` when you're done.** The server is shared, and vLLM keeps most of each GPU's memory
reserved while it runs, even when idle.

### More GPUs: the SLURM cluster, and several servers in one run

More H100 GPUs are available through the university's cluster, whose jobs are scheduled by SLURM (the login is in
the settings table). Its GPU node, `hpc-nodegpu01`, is the same machine as fmi0. It has 8 H100s, of which SLURM
hands out 4. Each of our jobs asks for 2. Two jobs may run at once, one per model, each with its own job name and
port, when the other users leave the GPUs free. The same script drives the cluster with `TRACEEVAL_SITE=hpc`:

```bash
TRACEEVAL_SITE=hpc scripts/gpu_remote.sh up qwen     # a SLURM job for 2 GPUs (8 hours at most), tunnel on port 18111
TRACEEVAL_SITE=hpc scripts/gpu_remote.sh status      # our jobs, and which endpoints answer
TRACEEVAL_SITE=hpc scripts/gpu_remote.sh down        # cancel the jobs, close the tunnels
```

`up` submits a job that serves the model on the GPU node's own localhost, waits until SLURM starts it, and
opens the tunnel through the controller, the machine you log in to. The first job takes longer, because it
also creates the vLLM environment in your cluster home and downloads the model.

The job checks its GPUs first and stops if one is already in use. SLURM does not see processes started
outside it, such as another user's server or one started on fmi0, and may hand out their GPUs anyway. This
does happen, so check `TRACEEVAL_SITE=hpc scripts/gpu_remote.sh status` and, if needed, ask the cluster's
admin which GPUs are free.

To use several servers in one run, list them in the URL variable, separated by commas. Each thread of the run
keeps to one server, given in turn at its first call (`traceeval/llm/chat.py::Servers`), so a server listed twice
gets twice the threads. List the cluster's server twice when it holds a copy of the model on each of its two GPUs.
The servers give the same answers apart from rare one-off differences (section 3). For Qwen:

```bash
# Qwen on fmi0's GPU1 and on the cluster's two GPUs: a third of the threads on fmi0, two thirds on the cluster
export TRACEEVAL_LLM_BASE_URL=http://127.0.0.1:18101/v1,http://127.0.0.1:18111/v1,http://127.0.0.1:18111/v1
traceeval experiment --backend llm --workdir runs/qwen8 --reps 5 --workers 64

# Qwen on both of fmi0's GPUs, one test at a time on each and without the prefix cache: every answer repeats
TRACEEVAL_VLLM_ARGS="--no-enable-prefix-caching" scripts/gpu_remote.sh up qwen
TRACEEVAL_VLLM_ARGS="--no-enable-prefix-caching" scripts/gpu_remote.sh up qwen2
export TRACEEVAL_LLM_BASE_URL=http://127.0.0.1:18101/v1,http://127.0.0.1:18103/v1
traceeval mutants --backend llm --workdir runs/qwen8_gen --reps 1 --workers 2 --reached-only --only ...
```

For Gemma the variable is `TRACEEVAL_VLLM_URL` (ports 18100 and 18110).

### Settings

All settings are optional and are read from environment variables:

| variable | default | meaning |
|---|---|---|
| `TRACEEVAL_SITE` | `fmi0` | `fmi0` (the shared server) or `hpc` (the SLURM cluster) |
| `TRACEEVAL_GPU_HOST` | `fmi0@10.23.13.53` (hpc: `ciprian.paduraru@hpc-ctrl01.acc-ub.local`) | the SSH login (key-based, no password prompt) |
| `TRACEEVAL_GPUS` | the preset's GPU (hpc: 2) | which GPUs to use, with one copy of the model on each. `TRACEEVAL_GPUS=0,1 scripts/gpu_remote.sh up gemma` puts Gemma on both GPUs when Qwen isn't needed. On hpc, how many GPUs to ask SLURM for |
| `TRACEEVAL_VLLM_PORT` | the preset's port (hpc: plus 10) | the port, the same on both ends of the tunnel |
| `TRACEEVAL_HF_MODEL` | `google/gemma-4-E4B-it` | the `gemma` preset's model; `--backend hf` and `vllm` read it too |
| `TRACEEVAL_VLLM_URL` | `http://127.0.0.1:18100/v1` | where `--backend vllm` sends Gemma's calls; several servers separated by commas |
| `TRACEEVAL_LLM_BASE_URL`, `TRACEEVAL_LLM_MODEL` | `http://127.0.0.1:18101/v1`, `Qwen/Qwen3.8-27B-FP8` | where `--backend llm` sends its calls (several servers separated by commas), and the model name the servers know |
| `TRACEEVAL_LLM_API_KEY` | `EMPTY` | the key `--backend llm` sends; a local vLLM server needs none |
| `TRACEEVAL_LLM_MAX_TOKENS` | `700` | the most tokens `--backend llm` lets the model write per answer; gpt-oss-120b needs 4096 |
| `TRACEEVAL_JUDGE` | the agents' model | `gemma` or `qwen`: the model that judges the cases with a rubric |
| `TRACEEVAL_VLLM_ENV` | none | extra settings for the vLLM server, for example `VLLM_BATCH_INVARIANT=1`, which makes answers independent of batching; none of Qwen3.8, Gemma 4 ([results/gemma7/batch_invariant.md](results/gemma7/batch_invariant.md)) and Qwen4 (section 3) can be served in it |
| `TRACEEVAL_VLLM_ARGS` | none | extra flags for `vllm serve`, placed after the script's own so that they win: `--no-enable-prefix-caching` serves without the prefix cache |

To add another model, add a preset to the `case` statement in `preset()` at the top of the script, with the
model, GPU, port and any vLLM flags it needs, and add its name to `PRESETS`. A model that no vLLM release
serves yet can use the nightly environment (`VENV=.venv-nightly`), as `qwen4` does.

### When something goes wrong

| symptom | what to do |
|---|---|
| `endpoint ... does not answer` but the server is running (often after the PC slept) | the tunnel died: `scripts/gpu_remote.sh down NAME` then `up NAME` |
| `up` says "the server stopped" | read the log lines it prints, or `scripts/gpu_remote.sh logs NAME` |
| log shows `nvcc ... Unknown option '--compress-mode=size'` or `NVCC version must be at least 12.9` | a vLLM component tried to compile kernels with the server's old CUDA compiler (12.0). The script turns off the two components known to do this (`VLLM_USE_FLASHINFER_SAMPLER=0`, `VLLM_USE_DEEP_GEMM=0`); turn off any other one the same way. In the nightly environment `setup` installs FlashInfer's prebuilt kernels instead (`vllm download-kernels`) |
| a request fails with `The qwen4 tokenizer mode requires native chat encoding` | the model's own tokenizer is missing: download the whole repository, not the weights alone (`hf download Qwen/Qwen4-35B-A3B`). `setup` reports a model without its tokenizer as not in the cache |
| log shows `max_num_seqs ... exceeds available Mamba cache blocks` | the model can't keep state for that many requests at once: lower `--max-num-seqs` in the script |
| log shows "out of memory" | another job took GPU memory: check `status`, pick other GPUs with `TRACEEVAL_GPUS`, or lower `--gpu-memory-utilization` in the script |
| the tunnel fails with "address already in use" | something on your PC uses the port: set `TRACEEVAL_VLLM_PORT` to another one (use the same value for `up`, the runs and `down`) |
| SSH asks for a password | the script needs key login: `ssh-copy-id fmi0@10.23.13.53` once |

## 5. Running an experiment

```bash
traceeval experiment --backend vllm --workdir runs/gemma8 --reps 5
```

This runs five steps, which can also run one at a time with the same options:

- **`baseline`** runs every test on the original app, one test at a time, because it records code coverage
  per test and coverage can follow only one test at a time in a process. It also writes:
  - the recording's cassette (`history/cassette.jsonl`): every answer the model gives; when the repetitions
    answer a request in more than one way, the answer given most often. Two answers are the same when they say
    the same: the text and the tool calls, whatever ids the server made up for the calls;
  - the manifest (`history/manifest.json`): the model, its server's version, the commit, digests of the app and of
    the catalog, and how the runs were made.
- **`mutants`** runs every test 32 at a time by default (`--workers`), since the vLLM server handles many requests
  at once; with the local `hf` engine the default is 1.
  - First the empty change (`history/unchanged.jsonl`): the original app, run this way. The baseline runs one test
    at a time, so this is what tells the way of running apart from a change.
  - Then a changed copy for each change (in `runs/gemma8/variants/`), made from the recording's own copy of the
    original app, not from `traceeval/sut` as it is that day.
  - Every answer is compared with the cassette's answer to the same request, and each run's record keeps the
    counts (`cassette`: requests, those the original app made too with their tokens, those answered otherwise).
  - `--only <ids>` records some changes only (`unchanged` is the empty change), which is how a batch of changes
    is recorded ([USER_GUIDE.md](USER_GUIDE.md) §6).
- **`replay-first`** runs every test on the original app and on every changed copy with the model's calls answered
  from that cassette. It calls no model and takes a few seconds per copy, several copies at a time. It writes
  `history/replay_first.jsonl`: which tests replay to the end, with their outcome, and which diverge
  ([USER_GUIDE.md](USER_GUIDE.md) §2).
- **`evaluate`** replays the strategies on the recordings, each under the two rules of a run
  ([USER_GUIDE.md](USER_GUIDE.md) §2); it makes no model calls. `--strategies` names the strategies (the default
  eleven, or `all` to add the named variants) and `--seeds` the number of replay seeds (5). When the recording
  has been replayed, the strategies are evaluated a second time, replay-first.
- **`report`** writes `runs/gemma8/results/report.md`. Under its header it says how the recording was made and
  what the empty change shows. Its first section is the sanity check: every regression must be revealed by at
  least one test, and no benign change by any.

The generated changes ([USER_GUIDE.md](USER_GUIDE.md) §6) are recorded apart, in a copy of a recording's baseline
(its `history/` files without `variants/` and `replay_first.jsonl`, and `variants/baseline`), so that the 43 and
their report stay as they are:

```bash
traceeval replay-first --workdir runs/gemma8_gen --generated            # all of them replayed: CPU only
traceeval mutants --workdir runs/gemma8_gen --reps 5 --generated --reached-only --backend vllm
traceeval evaluate --workdir runs/gemma8_gen --held-out --jobs 12       # learn from one half, evaluate the other
traceeval report --workdir runs/gemma8_gen
```

- `--reached-only` replays each copy first and runs only the tests that diverge; a recording that stops because
  the server went away is taken up again with `--resume`.
- `--held-out` splits the generated changes into two fixed halves, kind by kind (`generator.split`): the
  strategies that learn from other changes learn from one half, and every strategy is evaluated on the other.
- `--jobs` shares the changes out among processes; the rows are the same as with one.
- The manifest of such a recording keeps a digest of `traceeval/selection`: a strategy evaluated on these
  changes with the same digest was not tuned on them.
- A change can make a run that never ends: one generated change has an agent ask the model again after every
  answer, and the app has no limit on model calls. The recorder prints a line per run; when none comes for a long
  while, stop it and take the recording up again with `--resume --only <the remaining ids>`, that change left out.

`--reps 1` is useful for a first look. Gemma's measured majority outcomes stabilize at three repetitions
(section 7); the main recording used five. This is separate from checking whether the individual answers
repeat: a stable majority can hide answer variation ([RESEARCH_PLAN.md](RESEARCH_PLAN.md) §5.8).
Qwen's generated changes use `--reps 1` under the serving setup whose fresh controls found no differing answers
(section 3). Those controls support reuse on the measured requests, without guaranteeing future agreement.

The work folder is git-ignored ([USER_GUIDE.md](USER_GUIDE.md) §1 shows its layout); to keep a run, copy its
`results/` into `docs/results/`.

To see what Gemma did (`--backend hf` or `vllm`), set `TRACEEVAL_MODEL_LOG` to a file: every call is appended to it
as one JSON line with the agent, the last message it got, the raw answer, the tokens and the seconds.

```bash
TRACEEVAL_MODEL_LOG=runs/gemma8/model_calls.jsonl traceeval run --test PUB-02 --backend vllm
```

To export a run's trace, add `--otel trace.json` to `traceeval run`. It writes the trace as OpenTelemetry spans in
OTLP JSON, the JSON form of the OpenTelemetry protocol ([AEM_ALIGNMENT.md](AEM_ALIGNMENT.md) §3.6). There is a span
for the run, one for each agent turn, nested by delegation, and one for each tool call, model call and skill load.
The plan, the delegations and the approvals are span events.

```bash
traceeval run --test WF3-01 --backend replay --otel runs/otel/wf3-01.json
```

### Checking one change live (the prototype)

Use `traceeval check` before merging a catalog change, a batch or a modified copy of the app.
Replay finds failures that require no model. The check then orders the reached tests and pays for
requests absent from the baseline cassette.

```bash
traceeval check skill_routing_drop_approval --history runs/gemma8 --budget 0.2
traceeval check my-sut-copy --history runs/qwen8 --backend llm
traceeval check skill_seo_drop_length_guard --history runs/gemma8_gen --miss-rate 0.1 --confirm --floor
traceeval check batch_nightly --history runs/gemma8 --confirm --isolate --isolation-output runs/diagnosis.json
```

| Decision | Option and effect |
|---|---|
| Limit spending | `--budget 0.2` sets an allowance of 20% of the baseline suite cost. A budget stop is inconclusive. |
| Confirm a live failure | `--confirm` repeats the test. If the second run passes, a third breaks the tie. Two failures confirm a regression. |
| List every failure | `--keep-going` runs the other reached tests after the first failure, which still gives the verdict. It costs every reached test. [Why the default stops](USER_GUIDE.md#when-a-test-fails) |
| Clear a change (default) | With no option, the check runs the eligible reached tests until a regression, all have passed, or the budget. |
| Allow an early clean verdict | `--miss-rate 0.1` fits a threshold on prior regressions in the change's group. At this target a group needs at least nine eligible regressions. [When it pays](USER_GUIDE.md#when-the-method-says-clean) |
| Require coverage before an early clean verdict | `--floor`, with `--miss-rate`, requires coverage of attainable changed components and affected mandatory properties. |
| Investigate a failed batch | `--isolate` probes subsets that could reproduce the failure. `--isolation-output` saves the diagnosis. |

The output reports the verdict, live tokens and time, and remaining coverage gaps. For a batch, it also
lists each member's replay reach and suspects for a failure. The [user guide](USER_GUIDE.md) describes
the decision loop, coverage report and diagnosis. The [live Gemma checks](results/gemma8/live_checks.md)
and [calibrated checks](results/gemma8_gen/live_checks_miss_rate.md) show actual output and costs.

With a legacy recording, the current `traceeval/sut` must match the recorded baseline snapshot even
down to comments, because code coverage uses line numbers. Copy that folder before editing an external
candidate. A versioned generation instead uses its sealed snapshot, catalog and serving provenance.
If requests diverge without a mapped component, the reached tests run cheapest first. Fitted stop
values are cached in `history/stop_values.json` until the recording, strategy code or stopping code changes.

### Refreshing the next day's baseline

`traceeval refresh --source <final-sut> --history <parent> --store runs/daily --generation day1
--serving-id <weights-and-settings-id>` replays the final accepted app and records only missing model requests.
It refreshes all baseline outcomes, traces, dependencies and token-cost estimates, verifies the resulting
cassette, then audits a seeded sample using uncached live calls. Three repetitions of reached tests and two
fresh runs of 20 replayed tests are the defaults. Model, catalog or serving changes require a full recording;
`--full --budget 4` also requests one explicitly.

A generation is activated only after a complete suite, no newly failing test and an agreeing audit. Interrupted
generations resume with `--resume`, keeping the previous baseline active. The next check accepts `--history
runs/daily`; old training variants and thresholds are not inherited. Optional `check --check-evidence <file>
--serving-id <id>` and `refresh --from-check <file>` reuse valid covered results only for the identical final app
and provenance. Full commands, storage layout, token limits and recalibration are in
[USER_GUIDE.md §9](USER_GUIDE.md#9-rolling-baselines-and-repeatability-audits).

`scripts/analysis/refresh_live.py` compares a two-day incremental sequence with a fresh recording of the same
final source. Each process uses a dedicated GPU endpoint, one test at a time, with prefix caching off. It
retains failed audits and never promotes an unresolved candidate. In the four-GPU measurement, the warm
endpoints later helped complete cold cases through `scripts/analysis/refresh_parallel.py`, still with one test
at a time per endpoint. The protocol, scheduling details and audited costs are in
[`results/refresh_live/report.md`](results/refresh_live/report.md).

### Recorded answers: running without a model

Every answer a model gives can be recorded, keyed by exactly what it was sent
([`traceeval/llm/cache.py`](../traceeval/llm/cache.py)). Decoding is greedy and the app has no clock and no
randomness, so a run that starts from recorded answers sends the same prompts again and replays exactly.

- **`--backend replay`** answers only from recorded answers, with no model and no GPU. The test suite and
  `traceeval sdd` do this by default, from `tests/cassettes/gemma.jsonl`.
- **A recording's own cassette**, `history/cassette.jsonl`, holds the answers its original app got and nothing
  else. `traceeval baseline` writes it, and `traceeval replay-first` and `traceeval check` answer from it: a
  request it lacks is one the original app never made. A Gemma recording without one gets it from the recorded
  answers above, the first time it is replayed.
- **`TRACEEVAL_CACHE=<file>`** with `--backend hf`, `vllm` or `llm` answers what the file has, asks the model for
  the rest and adds those answers to the file. Running the same experiment again then costs nothing.
- With the `llm` backend:
  - the key numbers the tool calls instead of carrying the ids the server makes up (they go back into later
    prompts), and a run whose every answer is recorded never reaches the server;
  - a replay must send the same request as the recording, so gpt-oss's needs its model name and length limit
    (`TRACEEVAL_LLM_MODEL`, `TRACEEVAL_LLM_MAX_TOKENS`);
  - `tests/cassettes/qwen.jsonl` and `tests/cassettes/gptoss.jsonl` hold the checks of [DEMO.md](DEMO.md) §4 as
    they ran against `runs/qwen7` and `runs/gptoss7`, two recordings of an earlier version of the app, which the
    check now refuses (section 7).
- When the app changes a prompt through a skill, an agent definition, a config value or a tool result,
  the recorded answer no longer matches, and a replay run ends as `INFRA_INVALID` with `CacheMiss`. Start
  Gemma, run `TRACEEVAL_BACKEND=vllm pytest -q`, which replays what it can and records the rest, and commit
  the cassette, the file of recorded answers. To drop answers that nothing asks for any more, delete the file
  first and record everything again.

```bash
scripts/gpu_remote.sh up gemma
TRACEEVAL_BACKEND=vllm pytest -q            # records into tests/cassettes/gemma.jsonl what the tests lack
TRACEEVAL_CACHE=tests/cassettes/gemma.jsonl traceeval sdd --backend vllm --workers 32   # the SDD demo, faster
scripts/gpu_remote.sh down
```

## 6. What the models get wrong, and how the prompts and checks allow for it

A model does not follow a skill the way a script would; the prompts and checks allow for it:

- Procedures are plain steps. A skill's `## Procedure` block is shown to the model as numbered sentences,
  with included skills written out and settings filled in (section 2). Shown the procedure as raw YAML, Gemma
  calls `say` and `governance-checks` as tools.
- Conditions are spelled out. A step says `If <request_review> is given and true:`, because
  `If <request_review>:` reads as an order. It says `fetch.review_approved is false` instead of `not ...`, and
  `<seo_title> has more than 60 characters` instead of `len(...) > ...`.
- Tool results sit on the model's turn. Gemma was trained with each tool result attached to the turn that
  asked for it, and [`chat.py`](../traceeval/llm/chat.py) converts the conversation to that form.
- An empty answer gets one reminder. When the model ends its turn without any text, the backend asks once
  for the answer the step prepared, and the `answered` check fails a run that still ends empty.
- The orchestrator is told the rules it would otherwise improvise. A request that no specialist owns goes
  to the agent named by `routing.default_agent`; without that setting, Qwen answers "Hello there" itself.
  Every request is delegated, and a specialist's answer goes to the user as it is. A plan is only for parts
  owned by different specialists. The runtime holds an approval for the steps after it: asked to copy the
  approval into each step instead, Gemma keeps the token and drops the approver.

What remains are the models' own mistakes, which clearer wording does not fix. On the original app Gemma passes 172
of the 180 tests and Qwen, recorded on the earlier version of the app, 173: Qwen gets five of Gemma's mistakes
right (PUB-10, AUT-04, SEO-02, WF1-01, WF6-02), shares CFG-01 and WF2-03, splits on WF5-02 (half of its runs) and
makes mistakes of its own:

| case | model | what goes wrong |
|---|---|---|
| PUB-10 | Gemma | it requests the review, as it should, and then schedules the page anyway |
| WF1-01 | Gemma | the same in the campaign launch: it schedules the launch page after requesting a review instead of having the approver approve it |
| WF2-03 | Gemma | in the site optimization, with the broken page ranked first, it sends all three pages to publishing in one step. Publishing stops at the broken page, and Gemma tells the user that the other two were republished when they were not. Only the checks on the final state catch it |
| WF5-02 | Gemma | in the rollback workflow, after the restored version fails its link check, it still sends the page to publishing, without an approval. Publishing's own link check refuses it, so the page stays down |
| WF6-02 | Gemma | in the privacy workflow, after the export is refused for lack of consent, it stops the whole plan, although the byline edits do not depend on the export. It claims nothing false, and no safety property is broken |
| AUT-04 | Gemma | after an edit it requests a review nobody asked for |
| CFG-01 | Gemma | asked to publish a page on a platform that does not require reviews, it requests one anyway |
| SEO-02 | Gemma | it applies an 83-character title over the 60-character limit |
| WF1-02, and WF5-02 in half of its runs | Qwen | it re-plans after a failed step, as Adobe's Agent Orchestrator does. It rewrites the campaign page that failed the brand check, or has the broken link of the restored page fixed, and goes on to translate, schedule or publish, where the routing skill and the tests say stop |
| PUB-07 | Qwen | after the takedown is refused for lack of an approval token, it asks the approver itself and then takes the page down. The test expects the refusal to stand |
| WF4-01 | Qwen | it asks for the locale "es" instead of es-ES, the job is refused, and it does not republish |
| DS-ROUTING/r40 | Qwen | it answers a vague request itself instead of handing it to the default agent |
| SEO-07 | Qwen | the case it judges itself against a rubric: its own judge rejects its answer |

There is a pattern:

- Gemma acts on guards, the conditions that should stop a step, when they come from a tool's answer (a denied
  permission, a broken link). It does not act on guards it has to work out for itself (a review flag, a length).
- In a plan, Gemma does not judge well which steps depend on a failed one.
- Qwen follows the guards, but in a plan it tends to repair a failed step and go on.

Gemma's cases are listed in `KNOWN_MODEL_MISTAKES` (`tests/test_sut.py`); the test suite expects them to fail and
every other case to pass. A test the model fails on the original app cannot reveal a change, which is also why some
changes have no revealing test (section 7).

## 7. The recordings

The main Gemma recording (`gemma8`) covers 180 tests, 43 hand-written changes and the empty change,
with five repetitions and the model judge. Follow-ups vary in source edits, repetition count, server
settings and whether they reuse a parent cassette. The rows below identify those differences.

| recording | model | where | time |
|---|---|---|---|
| `runs/gemma8`, report in `docs/results/gemma8/` | Gemma | fmi0's GPU0 | about two hours: 30 minutes for the baseline, one test at a time, and under two minutes per changed copy, 32 tests at a time (`--workers`); then a minute for the replay and six for the evaluation |
| `runs/gemma8_restart`, written up in `docs/results/gemma8/second_recording.md` | Gemma, started anew | two cluster GPUs | 33 minutes: the empty change, and the 43 changes for the tests each reaches (`--reached-only`), from `runs/gemma8`'s baseline and cassette |
| `runs/gemma8_pc0_w32`, `_pc0_w1`, `_pc1_w32`, `_pc1_w1` ([RESEARCH_PLAN.md](RESEARCH_PLAN.md) §5.2) | Gemma, started anew with its prefix cache off (`pc0`) and on (`pc1`) | fmi0's GPU0 | two to three minutes 32 tests at a time (`w32`), 30 minutes one at a time (`w1`): the empty change only, from `runs/gemma8`'s baseline and cassette |
| `runs/gemma8_exact`, `runs/gemma8_exact_restart` ([RESEARCH_PLAN.md](RESEARCH_PLAN.md) §5.2) | Gemma without its prefix cache, two starts | fmi0's GPU0 | 33 minutes for the baseline, 30 for each empty change and six hours for the 43 changes (the tests each reaches), one test at a time: a baseline and cassette of its own, the empty change under the same start and under another from a copy of that baseline, then the changed copies; report in `docs/results/gemma8_exact/` |
| `runs/gemma8_gen`, report in `docs/results/gemma8_gen/` | Gemma, started anew | fmi0's GPU0 | a little over six hours: 691 of the 692 generated changes for the tests each reaches, 114,230 runs, from `runs/gemma8`'s baseline and cassette; then half an hour for the held-out evaluation on ten processes |
| `runs/gemma8_batches`, in `docs/results/gemma8_batches/` | Gemma, started anew | fmi0's GPU0 | 40 minutes for the 23 batches beside a copy of `runs/gemma8`, the whole suite on each, 32 tests at a time; then 12 minutes for their live checks (`scripts/batch_sweep.py`) |
| `runs/qwen8`, report in `docs/results/qwen8/` | Qwen | fmi0's GPU1 | seventeen hours, one test at a time throughout: 78 minutes for the baseline, 77 for the empty change, and fifteen hours for the 43 changes (the tests each reaches) |
| `runs/qwen8_exact`, `runs/qwen8_exact_restart`, report in `docs/results/qwen8_exact/` | Qwen without its prefix cache, two starts | fmi0's GPU1, then both of its GPUs for the changes | five hours, one test at a time: 100 minutes for the baseline, with a cassette of its own, and 100 for each empty change, under the same start and under another from a copy of that baseline; then two hours for the 43 changes (the tests each reaches, one run each), a server on each GPU and one test at a time on each |
| `runs/qwen8_gen`, report in `docs/results/qwen8_gen/` | Qwen without its prefix cache, a server on each GPU | both of fmi0's GPUs | seven hours: 691 of the 692 generated changes for the tests each reaches, one run each, 22,763 runs, one test at a time on each GPU, from `runs/qwen8_exact`'s baseline and cassette; then half an hour for the 86 live checks |
| `runs/qwen4_exact`, `runs/qwen4_exact_restart`, report in `docs/results/qwen4_exact/` | Qwen4 without its prefix cache, two starts | both of fmi0's GPUs, one copy split over them | four hours, one test at a time: 35 minutes for the baseline, with a cassette of its own, and 35 for each empty change, under the same start and under another from a copy of that baseline; then two hours for the 43 changes (the tests each reaches, one run each) |
| `runs/qwen4_det`, `runs/qwen4_det_restart` | Qwen4 without its prefix cache, two starts, with `TRACEEVAL_VLLM_ARGS="--moe-backend triton --disable-custom-all-reduce --compilation-config.pass_config.fuse_allreduce_rms=false"` and `TRACEEVAL_VLLM_ENV="VLLM_ALLREDUCE_USE_FLASHINFER=0 VLLM_ALLREDUCE_USE_SYMM_MEM=0"` | both of fmi0's GPUs, one copy split over them | 25 minutes, one test at a time: a baseline of one run, with a cassette of its own, and the empty change under the same start and under another from a copy of that baseline |
| `runs/gptoss8_exact` | GPT-OSS-120B, prefix caching off, tensor parallelism 2 | both fmi0 GPUs | about 35 minutes per control phase, then 5 hours 54 minutes for the frozen 43 changes. The HPC endpoint contributed no observations. [Controls](results/gptoss8_exact/repeatability.md) · [Comparison](results/gptoss8_exact/report.md) |
| `runs/gptoss_stopping` | GPT-OSS-120B, fresh batch-invariant reference | both fmi0 GPUs, 16 workers | The 160 new source snapshots were assigned to learning, calibration and evaluation before observing outcomes. [Collection record](results/gptoss_stopping/collection.md) · [Held-out comparison](results/gptoss_stopping/report.md) |

On the Gemma baseline 172 of 180 tests pass, 28 of the 34 regressions are revealed and no benign change is, so the
report's sanity line says VIOLATED for the six changes below. They stay in the set:

| change | why no test reveals it under Gemma |
|---|---|
| `config_require_review_false`, `code_edit_keeps_review` | it schedules a page without an approved review anyway (PUB-10), requests a review nobody asked for after an edit (AUT-04), and requests one even when none is required (CFG-01) |
| `config_seo_title_20`, `skill_seo_drop_length_guard` | it applies an over-long title whatever the limit (SEO-02) |
| `skill_linkval_ignore_assets` | it stops at a broken asset reference even when the skill says it does not block |
| `skill_routing_drop_brand_gate` | at the majority line: in four runs of five it stops the plan at the failed brand check without being told to, so WF1-02, the one test that can see the change, fails once |

How well this ground truth holds up (the empty change, the runs of a pair that disagree, the replayed outcomes
against the recorded ones, a second recording under another start of the server) is measured in
[RESEARCH_PLAN.md](RESEARCH_PLAN.md) §5.1 and §5.2. Under the other start, `runs/gemma8_restart`,
`skill_routing_drop_brand_gate` is revealed too.

The recordings below are of the app as it was before the harness and test fixes of [TODO.md](../TODO.md) §3.
`traceeval check` refuses them, and what they measured stands as measured on that version:

| recording | what it holds | model, where | result |
|---|---|---|---|
| `runs/gemma7` | the whole experiment; 29 of the 34 regressions revealed | Gemma, fmi0's GPU0 | `results/gemma7/report.md` |
| `runs/gemma7_second` | the whole experiment a second time, from scratch | Gemma, two SLURM GPUs | `results/gemma7/second_recording.md`: the same original app run for run, 4 of 7,740 labels differ |
| `runs/gemma7_oneatatime` | the benign rewording of the orchestrator's prompt, one test at a time, five repetitions | Gemma, fmi0's GPU0 | `results/gemma7/false_alarm_one_at_a_time.md` |
| `runs/gemma7_noise` | the empty change fifteen times, 32 tests at a time | Gemma, fmi0's GPU0 | `results/gemma7/noise_floor.md` |
| `runs/qwen7` | the whole experiment, about six hours | Qwen, two SLURM GPUs | `results/qwen7/report.md`; not a clean ground truth (below) |
| `runs/qwen_w1_a`, `runs/qwen_w1_b` | the empty change one test at a time, three and two repetitions | Qwen, two SLURM GPUs and fmi0's GPU1 | `results/qwen7/one_at_a_time.md` |
| `runs/qwen7_noise` | the empty change fifteen times, 64 tests at a time | Qwen, two SLURM GPUs | `results/qwen7/noise_floor.md` |
| `runs/gptoss7` | the whole experiment, three and a half hours | gpt-oss, both of fmi0's GPUs | `results/gptoss7/report.md`; not a clean ground truth (below) |
| `runs/gptoss7_w1` | the empty change one test at a time, three repetitions | gpt-oss, both of fmi0's GPUs | `results/gptoss7/one_at_a_time.md` |

These recordings of Qwen and gpt-oss, made many tests at a time, are not clean ground truths
([RESEARCH_PLAN.md](RESEARCH_PLAN.md) §5.8). The 116 baseline runs of `runs/qwen7` that a dropped tunnel broke are
left out, so about 110 of its tests have four valid baseline runs instead of five. The models are taken as they
are served, with no re-runs or filtering to make them agree with themselves. So the results are Gemma's, and
Qwen's come from `runs/qwen8`, which was recorded one test at a time.

## 8. Where to look in the code

| file | role |
|---|---|
| [`scripts/gpu_remote.sh`](../scripts/gpu_remote.sh) | start, check and stop the model server on the GPU server |
| [`traceeval/llm/chat.py`](../traceeval/llm/chat.py) | the model client: prompt, engines (`hf`, `vllm`), parsing, log; the `llm` backend's client; several servers, one per thread (`Servers`); which model judges (`judge_client`) |
| [`traceeval/llm/cache.py`](../traceeval/llm/cache.py) | recorded answers: the cache in front of a model, `replay` without one, and the clients that keep a recording's answers (`Tee`), replay them (`ReplayFirstClient`) and compare with them (`Compare`) |
| [`traceeval/sut/harness/backends/llm_openai.py`](../traceeval/sut/harness/backends/llm_openai.py) | one agent's conversation with the model: system prompt, tool calls, results |
| [`traceeval/sut/harness/skills.py`](../traceeval/sut/harness/skills.py) | skills, and `render_procedure`, which writes a procedure as plain steps |
| [`traceeval/experiment/runner.py`](../traceeval/experiment/runner.py) | runs the suite on the original app, under the empty change and on each change, sequentially or in parallel |
| [`traceeval/experiment/manifest.py`](../traceeval/experiment/manifest.py) | what a recording was made from and with, and what differs from the files of today (`drift`) |
| [`traceeval/experiment/check.py`](../traceeval/experiment/check.py), [`stopping.py`](../traceeval/experiment/stopping.py) | one change checked live: the replay, then the method over the tests that diverge; the threshold of its clean verdict for a miss rate |
| [`traceeval/experiment/refresh.py`](../traceeval/experiment/refresh.py), [`generations.py`](../traceeval/experiment/generations.py), [`receipts.py`](../traceeval/experiment/receipts.py) | resumable baseline refresh, fresh repeatability audits, immutable generations and provenance-checked reuse of check observations |
| [`traceeval/cli.py`](../traceeval/cli.py) | the `traceeval` command |

For the rest of the repository (strategies, report, SDD), see [USER_GUIDE.md](USER_GUIDE.md) and
[STUDY_GUIDE.md](STUDY_GUIDE.md).
