# Pipeline hoàn chỉnh: dùng Codex CLI để tối ưu prompt SciVer bằng Meta-Harness

## Trạng thái tài liệu

- Repo mục tiêu: `TruongDat05/SciVer`
- Nhánh phát triển: `feature/sciver-meta-harness-api`
- Nhánh cha: `feature/unified-benchmark-api`
- Proposer: Codex CLI chạy trên máy local
- Solver dùng trong prompt search: `gemma-4-26B-A4B-it` qua API hiện có
- Phạm vi V1: chỉ tối ưu prompt, không fine-tune và không thay đổi pipeline benchmark
- Kết quả cuối: prompt thắng được freeze và thêm vào SciVer dưới method `meta_cot`

---

# 1. Quyết định thiết kế quan trọng

Meta-Harness trong dự án này là một công cụ dùng ở giai đoạn phát triển:

```text
Codex CLI đọc prompt, score và error traces
→ đề xuất prompt candidates mới
→ Gemma remote API đánh giá candidates
→ lưu prompt, metrics và traces
→ lặp lại
→ chọn prompt tốt nhất trên validation
→ freeze prompt
→ đánh giá một lần trên held-out test
→ thêm prompt vào SciVer dưới method meta_cot
```

Đây là **prompt search/evolution**, không phải fine-tuning:

- không cập nhật trọng số Gemma;
- không dùng LoRA;
- không train neural network;
- không thay model trong cùng một experiment;
- không cho Codex sửa tùy ý benchmark giữa các iterations.

Tên mô tả chính xác cho nghiên cứu:

> A constrained Meta-Harness search space for prompt-harness optimization.

Không nên mô tả đây là full reproduction của toàn bộ Meta-Harness nếu V1 chỉ
tìm kiếm trên prompt.

---

# 2. Ranh giới thí nghiệm

## 2.1. Thành phần được tối ưu

Candidate chỉ được phép thay đổi:

```text
system/instruction prompt text
prompt organization
reasoning instructions written in the prompt
instructions for using textual and visual evidence
output-format instructions
```

Candidate được lưu dưới dạng dữ liệu khai báo:

```text
prompt.md
metadata.json
```

Candidate V1 không phải file Python tự do.

## 2.2. Thành phần phải được freeze

Trong một prompt-search experiment, tuyệt đối giữ nguyên:

```text
dataset records
paper-level split
dataset adapters
input normalization
claim text
paragraph/chart/table/image inputs
image preprocessing
image ordering
evidence ordering
solver provider
solver model
temperature
max output tokens
number of solver calls
answer parser
gold labels
metric definitions
existing cot prompt
existing cot method
existing CLI behavior
```

Các file đặc biệt cần bảo vệ:

```text
utils/dataset_adapters.py
utils/answer_parser.py
evaluation/metrics.py
utils/constant.py
model_inference/remote_client.py
model_inference/remote_config.py
```

Chỉ được sửa các file này khi một phase nêu rõ thay đổi additive cần thiết và có
equivalence test chứng minh hành vi cũ không đổi.

## 2.3. Ngoài phạm vi V1

```text
fine-tuning
LoRA
changing solver model between candidates
changing image order
changing context or evidence selection
changing number of solver calls
self-consistency with multiple solver calls
web search
retrieval changes
tool-use changes
arbitrary generated Python candidates
optimizing all four datasets at once
optimizing all four solver models at once
```

---

# 3. Phân biệt Codex proposer và Gemma solver

| Thành phần | Vai trò | Nơi chạy |
| --- | --- | --- |
| Codex CLI (`gpt-5.6-terra`, reasoning `medium`) | Phân tích lịch sử và sinh candidate prompts | Máy local |
| Meta-Harness orchestrator | Điều khiển iteration, budget, resume và logging | Máy local |
| gemma-4-26B-A4B-it | Solver cố định dùng để chấm prompt | Remote OpenAI-compatible API |
| SciVer | Dataset search/validation/final-test | Local hoặc storage được cấu hình |

Codex CLI chạy local không có nghĩa Codex model hoặc Gemma model chạy offline:

- Codex CLI có thể đăng nhập bằng tài khoản ChatGPT.
- Gemma vẫn được gọi bằng `API_KEY` và `API_URL` của benchmark hiện tại.
- Không tải model weights; solver chỉ chạy qua remote API.

---

# 4. Kiến trúc cuối cùng

```text
SciVer record
    ↓
existing dataset adapter
    ↓
existing multimodal input preparation
    ↓
PromptCandidate.prompt_text
    ↓
existing provider-neutral remote client
    ↓
raw response
    ↓
existing answer parser
    ↓
existing metrics + new reporting metrics
    ↓
candidate score + sanitized error traces
    ↓
Codex CLI proposer
    ↓
new PromptCandidate batch
    ↓
validate → evaluate → log → repeat
```

Outer loop:

```text
Evaluate original CoT baseline
    ↓
Build Codex proposer prompt from search history
    ↓
Run codex exec in read-only mode
    ↓
Parse structured candidate JSON
    ↓
Validate candidate prompts
    ↓
Smoke evaluation
    ↓
Screening evaluation
    ↓
Validation evaluation for survivors
    ↓
Update global frontier
    ↓
Apply early stopping or continue
    ↓
Freeze global best candidate
    ↓
Run final held-out test once
```

---

# 5. Branch workflow

Các nhánh giữ nguyên:

```text
main
reproduce-original
feature/unified-benchmark-api
feature/sciver-meta-harness-api
```

Quy tắc:

1. Toàn bộ Meta-Harness được phát triển ở:

   ```text
   feature/sciver-meta-harness-api
   ```

2. Không viết Meta-Harness lên `reproduce-original`.
3. Không sửa trực tiếp `main` trong quá trình search.
4. Sau khi có winner đã pass final test, chỉ đưa phần cần thiết vào nhánh benchmark
   được duy trì:

   ```text
   feature/unified-benchmark-api
   ```

5. Không merge toàn bộ search history/runtime artifacts về nhánh benchmark.
6. Luôn giữ method `cot` để tái tạo baseline.

Kiểm tra branch trước khi làm:

```bash
git branch --show-current
git status --short
git merge-base --is-ancestor feature/unified-benchmark-api HEAD
git diff feature/unified-benchmark-api...HEAD --stat
```

---

# 6. Cài và đăng nhập Codex CLI trên local

## 6.1. Cài đặt

Trên Linux/macOS:

```bash
curl -fsSL https://chatgpt.com/codex/install.sh | sh
```

Kiểm tra:

```bash
codex --version
```

## 6.2. Đăng nhập

Ưu tiên đăng nhập bằng ChatGPT để Codex proposer không cần API key nằm trong
Meta-Harness process:

```bash
codex login
codex login status
```

## 6.3. Dùng Codex CLI để triển khai từng phase

Từ repo SciVer:

```bash
cd /path/to/SciVer
git switch feature/sciver-meta-harness-api
codex --sandbox workspace-write --ask-for-approval on-request
```

Interactive Codex được dùng để:

- đọc repo;
- viết từng phase;
- thêm unit tests;
- chạy offline verification;
- báo cáo diff.

## 6.4. Dùng `codex exec` trong outer loop

Outer loop không mở interactive TUI. Nó gọi:

```bash
codex exec
```

Invocation chuẩn:

```bash
codex exec \
  --ephemeral \
  --sandbox read-only \
  --model gpt-5.6-terra \
  --config 'model_reasoning_effort="medium"' \
  --json \
  --output-schema meta_harness/proposer/candidate_batch.schema.json \
  -o workspace/meta_harness/runs/run_001/iteration_001/candidates.json \
  - < workspace/meta_harness/runs/run_001/iteration_001/proposer_prompt.txt \
  > workspace/meta_harness/runs/run_001/iteration_001/codex_events.jsonl
```

Ý nghĩa:

- `--ephemeral`: Codex không cần lưu session riêng; Meta-Harness tự lưu history.
- `--sandbox read-only`: Codex được đọc artifacts nhưng không tự sửa repo.
- `--json`: lưu event stream phục vụ audit.
- `--output-schema`: ép final output theo candidate JSON schema.
- `-o`: lưu final structured response.
- `-`: nhận toàn bộ proposer prompt từ stdin.

Tài liệu chính thức:

- [Codex CLI](https://learn.chatgpt.com/docs/codex/cli)
- [Codex non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode)
- [Codex command reference](https://learn.chatgpt.com/docs/developer-commands?surface=cli)

---

# 7. Cấu trúc repo cần đạt được

```text
SciVer/
├── main.py
│
├── model_inference/
│   ├── remote_api.py
│   ├── remote_client.py
│   ├── remote_config.py
│   └── ...
│
├── utils/
│   ├── benchmark_workflow.py
│   ├── dataset_adapters.py
│   ├── remote_input_processing.py
│   ├── answer_parser.py
│   ├── result_writer.py
│   └── constant.py
│
├── evaluation/
│   └── metrics.py
│
├── meta_harness/
│   ├── __init__.py
│   ├── config.py
│   ├── schemas.py
│   ├── candidates.py
│   ├── split_manager.py
│   ├── evaluator.py
│   ├── storage.py
│   ├── budget.py
│   ├── frontier.py
│   ├── orchestrator.py
│   │
│   └── proposer/
│       ├── __init__.py
│       ├── codex_cli.py
│       ├── prompt_builder.py
│       ├── candidate_batch.schema.json
│       └── prompts/
│           ├── system.md
│           ├── propose_iteration.md
│           └── repair_output.md
│
├── configs/
│   └── meta_harness/
│       ├── sciver_gemma_codex.example.json
│       └── sciver_gemma_codex.json
│
├── prompts/
│   ├── meta_harness/
│   │   └── baseline_cot.md
│   └── optimized/
│       ├── meta_harness_best_gemma.yaml
│       └── meta_harness_best_gemma.md
│
├── scripts/
│   ├── run_meta_harness.py
│   ├── finalize_meta_harness.py
│   └── evaluate_prompt_transfer.py
│
├── docs/
│   └── meta_harness/
│       ├── baseline_snapshot.md
│       ├── domain_spec.md
│       ├── architecture.md
│       ├── experiment_protocol.md
│       ├── implementation_plan.md
│       └── usage.md
│
├── tests/
│   └── meta_harness/
│       ├── fixtures/
│       ├── test_config.py
│       ├── test_candidate_schema.py
│       ├── test_baseline_equivalence.py
│       ├── test_split_manager.py
│       ├── test_evaluator.py
│       ├── test_storage.py
│       ├── test_codex_cli.py
│       ├── test_orchestrator.py
│       ├── test_final_test_isolation.py
│       └── test_end_to_end_offline.py
│
├── workspace/
│   └── meta_harness/
│       ├── candidates/
│       ├── runs/
│       └── traces/
│
├── AGENTS.md
├── .gitignore
└── pyproject.toml
```

Không bắt buộc tạo toàn bộ file trong một task. Mỗi phase chỉ tạo nhóm file cần
thiết cho phase đó.

---

# 8. Configuration chuẩn

File:

```text
configs/meta_harness/sciver_gemma_codex.json
```

Ví dụ:

```yaml
experiment:
  name: sciver-gemma-prompt-search-v1
  seed: 42
  output_root: workspace/meta_harness

dataset:
  name: SciVer
  path: /path/to/sciver.jsonl
  evidence_dir: /path/to/evidence
  group_key: paper_id

split:
  strategy: group
  search_ratio: 0.20
  validation_ratio: 0.20
  final_test_ratio: 0.60
  stratify_by:
    - label

solver:
  provider: openai_compatible
  model: gemma-4-26B-A4B-it
  api_key_env: API_KEY
  base_url_env: API_URL
  temperature: 0.0
  max_output_tokens: 2048
  timeout_seconds: 60
  max_retries: 3

proposer:
  provider: codex_cli
  command: codex
  model: gpt-5.6-terra
  reasoning_effort: medium
  sandbox: read-only
  ephemeral: true
  timeout_seconds: 1800
  candidates_per_iteration: 2
  max_prompt_chars: 12000

search:
  min_iterations: 5
  target_iterations: 10
  max_iterations: 15
  early_stop_patience: 3
  min_macro_f1_improvement: 0.005
  smoke_examples: 10
  screening_examples: 150
  validation_examples: null

selection:
  primary_metric: macro_f1
  secondary_metric: accuracy
  require_parse_coverage: 1.0
  token_tiebreak: lower

finalization:
  evaluate_baseline: true
  evaluate_winner: true
  allow_only_once: true
```

Các giá trị nhiệt độ, max token, timeout và retries phải được Codex lấy từ
pipeline hiện tại nếu repo đã định nghĩa chúng. Không được tự thay đổi chỉ để
khớp ví dụ này.

---

# 9. Dataset split và chống leakage

## 9.1. Nếu SciVer chỉ có một split 3.000 examples

Phải chia theo `paper_id`, không chia ngẫu nhiên từng claim:

```text
search: khoảng 20%
validation: khoảng 20%
final test: khoảng 60%
```

Do số claim trên mỗi paper khác nhau, số lượng thực tế có thể không đúng tuyệt
đối 600/600/1800.

## 9.2. Quyền truy cập

Codex proposer được đọc:

```text
search predictions
search gold labels
search error traces
validation aggregate metrics
candidate prompts
candidate metadata
candidate token usage
validation errors đã được tổng hợp và không chứa final-test data
```

Codex proposer không được đọc:

```text
final-test labels
final-test predictions
final-test metrics
final-test traces
final-test result paths
```

## 9.3. Split manifest

Lưu:

```json
{
  "seed": 42,
  "group_key": "paper_id",
  "dataset_hash": "...",
  "search_ids_hash": "...",
  "validation_ids_hash": "...",
  "final_test_ids_hash": "...",
  "overlap_count": 0
}
```

Test bắt buộc:

```python
assert search_paper_ids.isdisjoint(validation_paper_ids)
assert search_paper_ids.isdisjoint(final_test_paper_ids)
assert validation_paper_ids.isdisjoint(final_test_paper_ids)
```

Nếu dùng một phần của 3.000 examples để search hoặc validation thì không được gọi
toàn bộ 3.000 examples là final test độc lập.

---

# 10. Prompt candidate contract

Codex CLI phải trả candidate batch dạng:

```json
{
  "iteration": 1,
  "candidates": [
    {
      "candidate_id": "iter_001_candidate_01",
      "parent_id": "baseline_cot",
      "hypothesis": "Explicit contradiction checking will reduce false support predictions.",
      "prompt_text": "You are given a scientific claim and multimodal evidence...",
      "expected_tradeoff": "The prompt may produce slightly longer reasoning."
    }
  ]
}
```

## 10.1. Validation

Mỗi candidate phải:

- có ID duy nhất;
- có đúng parent đã tồn tại;
- có hypothesis falsifiable;
- có prompt không rỗng;
- không vượt `max_prompt_chars`;
- giữ đúng placeholders mà existing pipeline yêu cầu;
- giữ đúng output label vocabulary;
- không chứa example ID, paper ID hoặc gold answer cụ thể;
- không yêu cầu thay model;
- không yêu cầu gọi thêm solver;
- không yêu cầu bỏ qua images/evidence;
- không thay parser hoặc metric;
- không chứa API key, endpoint hoặc environment variable value.

## 10.2. Candidate bất biến

Sau khi tạo:

```text
candidate_id
prompt_text
source_hash
parent_id
hypothesis
```

không được sửa. Nếu cần repair, tạo candidate ID mới và ghi quan hệ với parent.

---

# 11. Runtime artifacts

```text
workspace/meta_harness/
├── registry.json
├── frontier.json
├── split_manifest.json
│
├── candidates/
│   └── iter_001_candidate_01/
│       ├── prompt.md
│       ├── metadata.json
│       ├── validation.json
│       ├── screening_metrics.json
│       └── validation_metrics.json
│
└── runs/
    └── run_001/
        ├── manifest.json
        ├── config_snapshot.yaml
        ├── iteration_history.jsonl
        ├── proposer_calls.jsonl
        ├── finalization.json
        └── iterations/
            └── iteration_001/
                ├── proposer_prompt.txt
                ├── codex_events.jsonl
                ├── candidates.json
                └── evaluation_summary.json
```

`.gitignore`:

```gitignore
workspace/meta_harness/runs/
workspace/meta_harness/traces/
workspace/meta_harness/candidates/*
!workspace/meta_harness/candidates/.gitkeep
```

Không lưu image base64 trong traces. Chỉ lưu:

```text
image path or stable logical reference
image hash
image index
MIME type
```

---

# 12. Codex CLI wrapper

File:

```text
meta_harness/proposer/codex_cli.py
```

Đây là nơi duy nhất runtime được phép dùng `subprocess`.

Pseudocode:

```python
def propose_with_codex(
    *,
    repo_root: Path,
    proposer_prompt_path: Path,
    output_schema_path: Path,
    output_path: Path,
    events_path: Path,
    timeout_seconds: int,
) -> CandidateBatch:
    env = build_sanitized_codex_environment()

    args = [
        "codex",
        "exec",
        "--ephemeral",
        "--sandbox",
        "read-only",
        "--json",
        "--output-schema",
        str(output_schema_path),
        "-o",
        str(output_path),
        "-",
    ]

    result = subprocess.run(
        args,
        cwd=repo_root,
        env=env,
        stdin=proposer_prompt_path.open("r", encoding="utf-8"),
        stdout=events_path.open("w", encoding="utf-8"),
        stderr=subprocess.PIPE,
        text=True,
        shell=False,
        timeout=timeout_seconds,
        check=False,
    )

    if result.returncode != 0:
        raise CodexCLIError(...)

    return parse_and_validate_candidate_batch(output_path)
```

## 12.1. Secret isolation

Codex child process không được nhận solver credentials:

```text
API_KEY
API_URL
SOLVER_API_KEY
SOLVER_API_URL
ANTHROPIC_API_KEY
OPENAI_API_KEY nếu môi trường local có biến này
```

Codex CLI dùng cached ChatGPT login của chính CLI.

Không log:

```text
authorization header
bearer token
full environment
API response headers containing secrets
```

## 12.2. Không dùng

```python
shell=True
os.system(...)
eval(...)
exec(...)
```

Không cho Codex CLI tự ghi candidate vào source tree. Codex chỉ trả JSON; Python
orchestrator validate rồi mới lưu candidate.

---

# 13. Iteration policy

## 13.1. Smoke

```yaml
iterations: 2
candidates_per_iteration: 2
smoke_examples: 10
screening_examples: 20
validation_examples: 20
```

Mục tiêu:

- Codex CLI invocation chạy được;
- JSON schema pass;
- Gemma request chạy được;
- parse coverage đạt 100%;
- artifacts được lưu đúng run directory;
- resume không chạy trùng candidate.

## 13.2. Pilot

```yaml
iterations: 5
candidates_per_iteration: 2
smoke_examples: 10
screening_examples: 100
validation_examples: 200
```

Mục tiêu:

- xác nhận proposer dùng được error traces;
- xác nhận candidate diversity;
- phát hiện prompt overlength hoặc parsing regressions;
- ước lượng chi phí main experiment.

## 13.3. Main

```yaml
min_iterations: 5
target_iterations: 10
max_iterations: 15
candidates_per_iteration: 2
early_stop_patience: 3
min_macro_f1_improvement: 0.005
smoke_examples: 10
screening_examples: 150
validation_examples: all
```

Không tự động chạy 20 iterations chỉ vì repo tham khảo dùng 20. Chạy nhiều hơn
không đảm bảo tốt hơn và có thể overfit validation.

## 13.4. Early stopping

Dừng khi:

```text
đã chạy ít nhất 5 iterations
AND
3 iterations liên tiếp không tạo candidate tăng validation Macro-F1
ít nhất 0.005 so với global best
```

Không dừng nếu iteration bị fail hoàn toàn do Codex CLI hoặc remote API error; lỗi
hạ tầng không được tính là một iteration không cải thiện.

---

# 14. Candidate evaluation funnel

Không chạy mọi candidate ngay trên full validation.

```text
Candidate schema validation
    ↓
Prompt static validation
    ↓
10-example smoke
    ↓
150-example screening
    ↓
Nếu đạt threshold mới chạy full validation
```

Candidate bị loại nếu:

- schema invalid;
- placeholders thiếu;
- output format không tương thích parser;
- parse coverage dưới yêu cầu;
- có unresolved API failures;
- Macro-F1 screening kém hơn threshold đã định;
- prompt vi phạm fixed boundary.

Threshold screening phải được ghi trước khi main run, ví dụ:

```yaml
screening:
  minimum_parse_coverage: 1.0
  minimum_macro_f1_delta_vs_baseline: -0.005
```

Cho phép một candidate hơi kém baseline ở screening đi tiếp nếu hypothesis mới và
nằm trong exploration quota. Quy tắc này phải cố định trước run.

---

# 15. Metrics và lựa chọn winner

## 15.1. Metrics

Primary:

```text
Macro-F1
```

Secondary:

```text
accuracy
per-class precision
per-class recall
per-class F1
confusion matrix
parse coverage
API failures
parse failures
input tokens
output tokens
estimated cost
latency
prompt length
```

Metric implementation phải tái sử dụng `evaluation/metrics.py` hoặc mở rộng
additive, không tạo định nghĩa mâu thuẫn.

## 15.2. Chọn global best

Không chọn prompt của iteration cuối.

Quy trình:

1. Lấy tất cả candidates đã hoàn tất validation từ mọi iteration.
2. Loại candidates có unresolved API failures.
3. Loại candidates không đạt parse coverage.
4. Chọn Macro-F1 validation cao nhất.
5. Tie-break bằng accuracy.
6. Nếu vẫn hòa, chọn prompt có average tokens thấp hơn.
7. Lưu winner source hash.

Ví dụ:

| Candidate | Iteration | Val Macro-F1 |
| --- | ---: | ---: |
| baseline_cot | 0 | 0.610 |
| iter_001_candidate_01 | 1 | 0.628 |
| iter_004_candidate_01 | 4 | **0.651** |
| iter_010_candidate_02 | 10 | 0.642 |

Winner là `iter_004_candidate_01`, không phải candidate cuối.

## 15.3. Stability check

Trước finalization:

- lấy top 3 candidates;
- đánh giá lại trên full validation nếu trước đó chỉ chạy subset;
- giữ nguyên model/config;
- so sánh per-example predictions;
- kiểm tra improvement không chỉ đến từ parse-format artifacts.

---

# 16. Final-test isolation

Sau khi chọn winner:

```text
freeze winner candidate ID
freeze prompt hash
freeze config hash
freeze split hash
mark run finalized
run baseline and winner on final test
block all later evolution for this run
```

`finalization.json`:

```json
{
  "run_id": "run_001",
  "finalized": true,
  "winner_candidate_id": "iter_004_candidate_01",
  "winner_prompt_hash": "...",
  "config_hash": "...",
  "split_hash": "...",
  "finalized_at": "...",
  "final_test_completed": false
}
```

Sau `finalized=true`:

```python
with pytest.raises(FinalizedRunError):
    experiment.run_next_iteration()
```

Final test chỉ chạy:

```text
gemma-4-26B-A4B-it + original cot
gemma-4-26B-A4B-it + frozen meta_cot
```

Nếu winner không cải thiện final test:

- báo cáo overfitting hoặc no generalization;
- không mở lại cùng run để chỉnh prompt;
- không dùng final-test errors làm proposer input;
- nếu cần nghiên cứu tiếp, tạo split/test mới và run ID mới.

---

# 17. Cross-model transfer sau khi tối ưu trên Gemma

Prompt search chỉ dùng:

```text
gemma-4-26B-A4B-it
```

Sau khi prompt được freeze, chạy cùng một prompt trên:

```text
Qwen2.5-VL-7B-Instruct
gemma-4-31B-it
gemma-4-26B-A4B-it
gemma-3-27b-it
```

Ma trận final evaluation:

| Model | `cot` | Frozen `meta_cot` |
| --- | --- | --- |
| Qwen2.5-VL-7B-Instruct | ✓ | ✓ |
| gemma-4-31B-it | ✓ | ✓ |
| gemma-4-26B-A4B-it | ✓ | ✓ |
| gemma-3-27b-it | ✓ | ✓ |

Quy tắc:

- không sửa `meta_cot` theo từng Gemma;
- không chạy thêm Meta-Harness iterations cho Gemma trong transfer study;
- giữ cùng held-out test;
- báo cáo từng model riêng;
- báo cáo macro average qua bốn model như secondary summary.

Kết luận nghiên cứu có thể phân biệt:

```text
in-model improvement on gemma-4-26B-A4B-it
cross-model transfer to the other supported models
model-specific regressions
```

Nếu tối ưu riêng một prompt cho mỗi model, đó là thí nghiệm khác:

```text
per-model optimization upper bound
```

Không trộn nó với cross-model transfer.

---

# 18. Đưa winner trở lại SciVer

Không ghi đè:

```text
COT_PROMPT
method=cot
```

Thêm:

```text
prompts/optimized/meta_harness_best_gemma.md
prompts/optimized/meta_harness_best_gemma.yaml
method=meta_cot
```

Metadata:

```yaml
candidate_id: iter_004_candidate_01
source_run_id: sciver-gemma-prompt-search-v1
optimized_for_model: gemma-4-26B-A4B-it
baseline_method: cot
method: meta_cot
validation_macro_f1: 0.651
baseline_validation_macro_f1: 0.610
prompt_hash: "..."
split_hash: "..."
solver_temperature: 0.0
solver_max_output_tokens: 2048
```

`meta_cot` phải đi qua cùng:

```text
dataset adapter
input processing
image serialization
remote client
answer parser
result writer
metrics
```

với `cot`. Khác biệt duy nhất là prompt text.

---

# 19. Phase-by-phase implementation

## Phase 0 — Baseline audit

### Mục tiêu

Xác nhận nhánh Meta-Harness kế thừa đầy đủ unified four-dataset benchmark.

### Chỉ được tạo

```text
docs/meta_harness/baseline_snapshot.md
```

### Không sửa runtime

### Kiểm tra

```bash
git branch --show-current
git status --short
git merge-base --is-ancestor feature/unified-benchmark-api HEAD
git diff feature/unified-benchmark-api...HEAD --stat
python -m compileall -q .
pytest -q
git diff --check
```

### Definition of done

- branch đúng;
- test cũ pass;
- không live API call;
- baseline code paths được ghi rõ;
- chưa có runtime Meta-Harness code.

---

## Phase 1 — Domain specification và implementation plan

### Tạo

```text
docs/meta_harness/domain_spec.md
docs/meta_harness/architecture.md
docs/meta_harness/experiment_protocol.md
docs/meta_harness/implementation_plan.md
```

### Sửa

```text
AGENTS.md
```

Chỉ append section ngắn, giữ toàn bộ instruction cũ.

### Spec bắt buộc

- prompt-only search;
- fixed Gemma solver;
- Codex CLI proposer;
- allowed subprocess boundary;
- split by `paper_id`;
- final-test isolation;
- iteration/early stopping;
- winner export as `meta_cot`;
- cross-model transfer protocol;
- explicit unknowns.

### Definition of done

- chưa tạo runtime modules;
- không còn mơ hồ về fixed/searchable boundary;
- `AGENTS.md` trỏ tới implementation plan.

---

## Phase 2 — Callable prompt override và baseline equivalence

### Mục tiêu

Existing benchmark phải nhận prompt text như một dependency nhưng CLI cũ và
`cot` behavior không đổi.

### Có thể sửa

```text
utils/benchmark_workflow.py
utils/remote_input_processing.py
main.py
```

Chỉ sửa khi cần để expose callable API.

### Tạo

```text
prompts/meta_harness/baseline_cot.md
tests/meta_harness/test_baseline_equivalence.py
```

### Equivalence

```python
old_request = build_existing_cot_request(example)
new_request = build_request(example, prompt_override=baseline_prompt)

assert new_request == old_request
assert parse(new_fake_response) == existing_parse(new_fake_response)
```

### Không được đổi

- original CoT prompt;
- image order;
- parser;
- result schema;
- existing CLI flags;
- provider behavior.

### Definition of done

Baseline prompt override tạo model-visible request giống pipeline cũ.

---

## Phase 3 — Config và paper-level split

### Tạo

```text
meta_harness/config.py
meta_harness/split_manager.py
configs/meta_harness/sciver_gemma_codex.example.json
tests/meta_harness/test_config.py
tests/meta_harness/test_split_manager.py
```

### Yêu cầu

- deterministic group split;
- `paper_id` không overlap;
- manifest và hashes;
- final-test IDs không được expose qua public proposer API;
- config không chứa secret value.

### Definition of done

Split có thể tái tạo từ seed, dataset hash và config.

---

## Phase 4 — Candidate schema và storage

### Tạo

```text
meta_harness/schemas.py
meta_harness/candidates.py
meta_harness/storage.py
tests/meta_harness/test_candidate_schema.py
tests/meta_harness/test_storage.py
```

### Yêu cầu

- structured candidate schema;
- deterministic serialization;
- immutable prompt source;
- unique ID;
- atomic writes;
- registry status;
- no image base64;
- no API secrets.

### Definition of done

Candidate có thể create, validate, store và reload bằng unit tests.

---

## Phase 5 — Evaluator và sanitized traces

### Tạo

```text
meta_harness/evaluator.py
tests/meta_harness/test_evaluator.py
tests/meta_harness/test_end_to_end_offline.py
```

### Yêu cầu

- gọi existing remote client abstraction;
- gọi existing answer parser;
- gọi existing metrics;
- phân biệt API failure và parse failure;
- fake solver trong tests;
- không live API trong pytest;
- trace không chứa base64 hoặc credentials.

### Definition of done

Fake evaluation chạy end-to-end và metrics khớp existing evaluator.

---

## Phase 6 — Codex CLI proposer

### Tạo

```text
meta_harness/proposer/__init__.py
meta_harness/proposer/codex_cli.py
meta_harness/proposer/prompt_builder.py
meta_harness/proposer/candidate_batch.schema.json
meta_harness/proposer/prompts/system.md
meta_harness/proposer/prompts/propose_iteration.md
meta_harness/proposer/prompts/repair_output.md
tests/meta_harness/test_codex_cli.py
```

### Tests

Mock `subprocess.run` và kiểm tra:

- fixed args;
- `shell=False`;
- `--sandbox read-only`;
- `--ephemeral`;
- `--output-schema`;
- timeout;
- sanitized environment;
- non-zero exit handling;
- malformed JSON handling;
- duplicate ID rejection.

### Definition of done

Tests pass mà không cần Codex login và không gọi Codex thật.

---

## Phase 7 — Orchestrator, frontier, budget và resume

### Tạo

```text
meta_harness/budget.py
meta_harness/frontier.py
meta_harness/orchestrator.py
scripts/run_meta_harness.py
tests/meta_harness/test_orchestrator.py
```

### Loop

```python
evaluate_baseline()

for iteration in range(1, max_iterations + 1):
    if budget.exhausted or early_stopper.should_stop:
        break

    batch = proposer.propose(history=searchable_history)

    for candidate in batch.candidates:
        validate(candidate)
        smoke(candidate)
        screen(candidate)

        if should_promote(candidate):
            validate_full(candidate)

    update_global_frontier()
    update_early_stopping()
    save_checkpoint()
```

### Resume

- không chạy lại candidate hoàn tất;
- không thay config hoặc split âm thầm;
- config hash mismatch phải fail;
- solver model mismatch phải fail;
- finalized run không resume.

### Definition of done

Offline fake run chạy nhiều iterations và resume đúng.

---

## Phase 8 — Finalization và winner export

### Tạo

```text
scripts/finalize_meta_harness.py
tests/meta_harness/test_final_test_isolation.py
```

### Yêu cầu

- chọn global best;
- freeze hashes;
- block future evolution;
- final test baseline và winner;
- export winner prompt/metadata;
- không tự sửa `utils/constant.py`;
- không tự merge branch.

### Definition of done

Final-test paths không xuất hiện trong proposer tools/context.

---

## Phase 9 — Integrate `meta_cot`

### Tạo

```text
prompts/optimized/meta_harness_best_qwen.md
prompts/optimized/meta_harness_best_qwen.yaml
```

### Có thể sửa

```text
utils/constant.py hoặc prompt registry hiện có
utils/benchmark_workflow.py
main.py
relevant tests
```

### Yêu cầu

- additive method `meta_cot`;
- original `cot` unchanged;
- same input and output behavior;
- metadata recorded in manifest;
- dry-run output identifies prompt hash.

### Definition of done

`cot` và `meta_cot` chỉ khác prompt text.

---

## Phase 10 — Main Gemma experiment

### Thứ tự

```text
dry_run
→ smoke
→ pilot
→ review cost and traces
→ main search
→ freeze winner
→ final Gemma baseline vs winner
```

### Không chạy main nếu

- parse coverage chưa đạt yêu cầu;
- split overlap;
- baseline equivalence fail;
- candidate JSON thường xuyên invalid;
- resume chưa được test;
- API failures chưa được phân biệt khỏi model errors.

---

## Phase 11 — Four-model transfer

### Tạo

```text
scripts/evaluate_prompt_transfer.py
```

### Chạy

```text
4 models × 2 methods × same final test
```

### Không làm

- re-optimize prompt theo Gemma;
- thay prompt wording cho từng model;
- trộn search results với final results;
- gọi transfer result là independent test nếu model đã được dùng trong search.

---

## Phase 12 — Mở rộng sang bốn datasets

Chỉ thực hiện sau khi SciVer pipeline hoàn chỉnh.

Datasets:

```text
SciVer
SciAtomicBench
MuSciClaims
SciClaimEval
```

Hai hướng nghiên cứu phải tách rõ:

1. Gemma/SciVer-optimized prompt transfer sang dataset khác.
2. Meta-Harness search riêng trên multi-dataset validation objective.

Không trộn hai hướng trong cùng bảng kết quả.

---

# 20. AGENTS.md section đề xuất

Append:

```markdown
## Meta-Harness CLI prompt search

Read `docs/meta_harness/implementation_plan.md` before significant
Meta-Harness changes.

### Frozen benchmark behavior

Do not change dataset adapters, normalized examples, image or evidence order,
solver configuration, answer parsing, metric semantics, the existing `cot`
prompt, or existing CLI behavior during prompt search.

### Searchable surface

V1 candidates may change prompt text only. Candidates are declarative artifacts,
not executable Python modules.

### Codex CLI proposer

The only permitted runtime subprocess is the narrowly scoped `codex exec`
invocation in `meta_harness/proposer/codex_cli.py`. It must use `shell=False`,
read-only sandboxing, a structured output schema, a timeout, and a sanitized
environment that excludes solver credentials.

### Data isolation

The proposer may inspect search and validation artifacts only. It must never
inspect final-test labels, predictions, metrics, traces, or paths. A finalized
run cannot resume evolution.

### Verification

Tests must not make network requests. Live API runs require an explicit flag.
Codex must not commit or push.
```

---

# 21. Prompt template gửi Codex cho mỗi implementation phase

```text
You are working locally on branch feature/sciver-meta-harness-api.

Read AGENTS.md and:
- docs/meta_harness/domain_spec.md
- docs/meta_harness/architecture.md
- docs/meta_harness/experiment_protocol.md
- docs/meta_harness/implementation_plan.md

Implement only Phase <N>: <NAME>.

Research boundary:
- This is prompt-only Meta-Harness optimization.
- The fixed solver is gemma-4-26B-A4B-it.
- Codex CLI is the proposer.
- Keep dataset loading, normalized input, image/evidence ordering, solver
  configuration, parser, metrics, original cot prompt, and existing CLI behavior
  unchanged.
- Do not access or expose final-test artifacts.

Scope:
- Create: <FILES>
- Modify only if necessary: <FILES>
- Do not modify: <FORBIDDEN FILES>

Before editing:
1. Inspect current implementation and relevant tests.
2. Summarize current behavior.
3. List exact files you plan to change.
4. Identify compatibility and leakage risks.
5. Stop and report if the requested phase conflicts with existing architecture.

Implementation rules:
- Make the smallest additive change.
- Do not make live API requests.
- Mock HTTP and subprocess calls.
- Do not install dependencies unless the phase explicitly requires one.
- Do not commit or push.
- Preserve all existing user changes.

Testing:
- Add focused tests for new behavior.
- Run:
  python -m compileall -q .
  pytest -q
  git diff --check

Before finishing:
1. Review the diff for unrelated changes.
2. Verify that no API key, authorization header, image base64, gold-label
   leakage, or final-test artifact was introduced.
3. Report files created, files modified, tests added, commands run, results,
   and remaining risks.
4. Stop after this phase.
```

---

# 22. Prompt đầu tiên gửi Codex

```text
You are working locally in the SciVer repository on branch
feature/sciver-meta-harness-api.

This task covers Phase 0 and Phase 1 documentation only. Do not implement
runtime Meta-Harness modules.

Goal:
Document a constrained Meta-Harness integration where Codex CLI runs locally as
the proposer (`gpt-5.6-terra`, medium reasoning) and gemma-4-26B-A4B-it remains
the fixed remote OpenAI-compatible API solver. Candidate
harnesses may change prompt text only. The winning prompt will later be frozen
and exposed as a new SciVer method named meta_cot, while the original cot method
remains unchanged.

Read:
- AGENTS.md
- main.py
- model_inference/remote_api.py
- model_inference/remote_client.py
- model_inference/remote_config.py
- utils/benchmark_workflow.py
- utils/dataset_adapters.py
- utils/remote_input_processing.py
- utils/answer_parser.py
- utils/constant.py
- utils/result_writer.py
- evaluation/metrics.py
- all relevant tests

If a local read-only copy of Stanford Meta-Harness is available, read:
- ONBOARDING.md
- reference_examples/text_classification/README.md
- reference_examples/text_classification/meta_harness.py
- reference_examples/text_classification/benchmark.py
- reference_examples/text_classification/inner_loop.py
- reference_examples/text_classification/claude_wrapper.py
- reference_examples/text_classification/config.yaml
- reference_examples/text_classification/.claude/skills/meta-harness/SKILL.md
- reference_examples/text_classification/tests/test_evolution_contracts.py

Treat that external repository as read-only reference material. Do not copy or
commit it.

Create:
- docs/meta_harness/baseline_snapshot.md
- docs/meta_harness/domain_spec.md
- docs/meta_harness/architecture.md
- docs/meta_harness/experiment_protocol.md
- docs/meta_harness/implementation_plan.md

Append only a concise Meta-Harness CLI section to AGENTS.md.

The documentation must define:
- current benchmark architecture and baseline behavior;
- fixed and searchable boundaries;
- Codex CLI proposer versus Gemma solver roles;
- the single allowed subprocess boundary for codex exec;
- sanitized environment and secret handling;
- declarative prompt candidate schema;
- paper_id split and final-test isolation;
- smoke, pilot and main iteration policy;
- early stopping;
- metrics and winner selection;
- winner export as meta_cot;
- Gemma-first optimization and four-model transfer evaluation;
- allowed and forbidden paths per phase;
- test and definition-of-done requirements.

Before editing:
1. Verify the current branch.
2. Verify whether feature/unified-benchmark-api is an ancestor.
3. Inspect git status and preserve all existing changes.
4. Run the existing offline tests.

Do not:
- create runtime Meta-Harness Python modules;
- make network or live API calls;
- change prompts, parser, metrics, dataset behavior, image order, or CLI behavior;
- commit or push;
- guess missing interfaces.

Run:
- python -m compileall -q .
- pytest -q
- git diff --check
- git status --short
- git diff --name-only

Finish with the documentation diff, test results, unresolved decisions, and
confirmation that runtime behavior did not change. Stop after this phase.
```

---

# 23. Local experiment commands

## 23.1. Offline

```bash
python -m compileall -q .
pytest -q
python scripts/run_meta_harness.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --run-id sciver-gemma-meta-dry-run \
  --dry-run \
  --max-iterations 2 \
  --max-candidates 4
```

## 23.2. Smoke

```bash
python scripts/run_meta_harness.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --run-id sciver-gemma-meta-smoke-v1 \
  --max-iterations 2 \
  --max-candidates 4 \
  --max-solver-calls 100000 \
  --max-tokens 5000000 \
  --max-wall-time 1800 \
  --max-consecutive-failures 2 \
  --patience 2 \
  --min-delta 0.005 \
  --min-iterations 2 \
  --live-api
```

## 23.3. Pilot

```bash
python scripts/run_meta_harness.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --run-id sciver-gemma-meta-pilot-v1 \
  --max-iterations 5 \
  --max-candidates 10 \
  --max-solver-calls 100000 \
  --max-tokens 20000000 \
  --max-wall-time 7200 \
  --max-consecutive-failures 3 \
  --patience 3 \
  --min-delta 0.005 \
  --min-iterations 5 \
  --live-api
```

## 23.4. Main

```bash
python scripts/run_meta_harness.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --run-id sciver-gemma-meta-main-v1 \
  --max-iterations 15 \
  --max-candidates 30 \
  --max-solver-calls 100000 \
  --max-tokens 100000000 \
  --max-wall-time 86400 \
  --max-consecutive-failures 3 \
  --patience 3 \
  --min-delta 0.005 \
  --min-iterations 5 \
  --live-api
```

## 23.5. Resume

```bash
python scripts/run_meta_harness.py \
  --config configs/meta_harness/sciver_gemma_codex.example.json \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path workspace/meta_harness/data/sciver_validation.json \
  --resume sciver-gemma-meta-main-v1 \
  --live-api
```

## 23.6. Finalize

```bash
python scripts/finalize_meta_harness.py \
  --run-id sciver-gemma-meta-main-v1 \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path /absolute/path/to/SciVer/testset.json \
  --confirm-final-test \
  --live-api
```

## 23.7. Cross-model transfer

```bash
python scripts/run_meta_cot_transfer.py \
  --run-id sciver-gemma-meta-main-v1 \
  --split-manifest workspace/meta_harness/data/sciver_split.json \
  --dataset-path /absolute/path/to/SciVer/testset.json \
  --confirm-final-test \
  --live-api
```

---

# 24. Review gate sau mỗi Codex phase

```bash
git status --short
git diff --stat
git diff --name-only
git diff
python -m compileall -q .
pytest -q
git diff --check
```

Secret/leakage scan:

```bash
git diff | grep -iE \
  "api[_-]?key|authorization|bearer|base64|final[_-]?test|gold[_-]?label"
```

Không tự động kết luận mọi match là lỗi; review context của từng match.

Nếu phase chỉ cho phép sửa năm file nhưng Codex sửa hai mươi file:

1. không commit;
2. yêu cầu Codex giải thích từng file;
3. revert hoặc thu hẹp diff theo cách không làm mất user changes;
4. chạy lại test.

User tự commit sau khi review:

```bash
git add <approved-files>
git commit -m "<phase-specific message>"
```

Codex không commit hoặc push.

---

# 25. Experiment reporting cho paper

## 25.1. Gemma optimization

Báo cáo:

| Method | Accuracy | Macro-F1 | Parse coverage | Input tokens | Output tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| gemma-4-26B-A4B-it + CoT | ... | ... | ... | ... | ... |
| gemma-4-26B-A4B-it + Meta-CoT | ... | ... | ... | ... | ... |

## 25.2. Cross-model transfer

| Model | CoT Macro-F1 | Frozen Meta-CoT Macro-F1 | Delta |
| --- | ---: | ---: | ---: |
| Qwen2.5-VL-7B-Instruct | ... | ... | ... |
| gemma-4-31B-it | ... | ... | ... |
| gemma-4-26B-A4B-it | ... | ... | ... |
| gemma-3-27b-it | ... | ... | ... |

## 25.3. Statistical comparison

Trên held-out final test:

- paired bootstrap confidence interval cho delta Macro-F1;
- McNemar test trên paired correctness;
- per-class analysis;
- error categories cho text, chart và table cases;
- report token/cost trade-off.

Không chỉ báo cáo best validation score.

---

# 26. Failure handling

## Codex CLI failure

- lưu exit code và sanitized stderr;
- không tính iteration hạ tầng fail vào early stopping;
- retry tối đa một lần nếu config cho phép;
- malformed output đi qua repair prompt hoặc tạo proposer call mới;
- không tự sửa JSON bằng heuristic làm thay đổi prompt âm thầm.

## Remote API failure

- retry theo existing remote client;
- phân biệt timeout/rate-limit/server error;
- không tính API failure thành prediction sai;
- không chọn winner khi candidate còn unresolved failures.

## Parse failure

- lưu raw response đã sanitize;
- tính vào parse coverage;
- không sửa parser giữa candidates;
- proposer chỉ được thay output instruction trong prompt.

## Interrupted run

- checkpoint sau mỗi candidate;
- atomic registry write;
- resume theo run ID;
- không thay config, model hoặc split.

---

# 27. Checklist trước main run

- [ ] Đúng branch `feature/sciver-meta-harness-api`.
- [ ] Parent `feature/unified-benchmark-api` được xác nhận.
- [ ] Existing tests pass.
- [ ] Baseline equivalence test pass.
- [ ] Codex CLI đã login.
- [ ] `codex exec` mock tests pass.
- [ ] Codex environment không có solver credentials.
- [ ] Candidate output schema pass.
- [ ] Split theo `paper_id`.
- [ ] Search/validation/final paper IDs không overlap.
- [ ] Split hashes được lưu.
- [ ] Gemma model/config được freeze.
- [ ] Original `cot` không đổi.
- [ ] Smoke run pass.
- [ ] Pilot run đã review cost và traces.
- [ ] Early stopping được cấu hình trước main.
- [ ] Final-test paths bị chặn khỏi proposer.
- [ ] Resume test pass.
- [ ] Không có live request trong pytest.

---

# 28. Checklist trước tích hợp winner

- [ ] Winner là global best, không mặc định là candidate cuối.
- [ ] Top candidates đã được stability-check trên validation.
- [ ] Winner prompt hash được freeze.
- [ ] Run được mark finalized.
- [ ] Baseline và winner chạy trên cùng final test.
- [ ] Final test chưa từng được proposer xem.
- [ ] `cot` vẫn giữ nguyên.
- [ ] Winner được thêm dưới `meta_cot`.
- [ ] Prompt metadata có run ID, model, config hash và split hash.
- [ ] Cross-model transfer dùng nguyên prompt frozen.
- [ ] Runtime search artifacts không được merge vào benchmark branch.

---

# 29. Thứ tự thực hiện ngắn gọn

```text
0. Audit baseline
1. Write specs and AGENTS rules
2. Add callable prompt override + equivalence test
3. Add paper-level split
4. Add candidate schema and storage
5. Add evaluator and traces
6. Add Codex CLI proposer wrapper
7. Add orchestrator, budget, resume and early stopping
8. Add finalization and test isolation
9. Run smoke and pilot
10. Run main Gemma search
11. Freeze global best prompt
12. Run final Gemma baseline vs meta_cot
13. Integrate meta_cot without overwriting cot
14. Transfer-test same prompt on the other three supported models
15. Optionally extend to four datasets
```

Checkpoint quan trọng nhất trước khi triển khai outer loop:

```text
baseline prompt override tạo chính xác cùng model-visible request
và cùng prediction parsing với existing CoT pipeline
```

Checkpoint quan trọng nhất trước khi công bố kết quả:

```text
winner được chọn hoàn toàn bằng validation
và final test chỉ được chạy sau khi prompt/config/split đã freeze
```

---

# 30. Nguồn tham khảo

- [Stanford Meta-Harness](https://github.com/stanford-iris-lab/meta-harness)
- [Meta-Harness onboarding](https://github.com/stanford-iris-lab/meta-harness/blob/main/ONBOARDING.md)
- [Text-classification reference experiment](https://github.com/stanford-iris-lab/meta-harness/tree/main/reference_examples/text_classification)
- [Codex CLI](https://learn.chatgpt.com/docs/codex/cli)
- [Codex non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode)
- [Codex command reference](https://learn.chatgpt.com/docs/developer-commands?surface=cli)
- [Qwen2.5-VL-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct)
