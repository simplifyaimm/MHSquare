"""Subject kits: a series' own visual vocabulary + facts, on top of the look (direction.kit).

A kit adds a stylesheet (themes/kits/<name>.css), a scene-writer doc with the components and ACCURATE technical
details to show (API names, request/response shapes), and a short planner note. The drawings are our own (line
icons from the icon library, paper cards) — never a vendor's artwork — so the series looks original.
"""

from pathlib import Path

KITS_DIR = Path(__file__).parent / "themes" / "kits"

BEDROCK_DOC = """## KIT: Amazon Bedrock — show the real mechanics, accurately, in our own drawings
Components (loaded):
- Account wall: <div class="bk-account locked" style="left;top;width;height"><span class="tab"><i data-icon="lock"></i>
  AWS account · ap-south-1</span></div> — everything that stays inside the company's account sits inside it.
- Service: <div class="bk-svc"><i data-icon="server"></i><div><small>bedrock-runtime</small><b>Amazon Bedrock</b></div></div>
  (.on = active). Other services the same way: <small>s3</small><b>Policy PDFs</b>, <small>iam</small><b>Permissions</b>,
  <small>cloudwatch</small><b>Logs</b>, <small>knowledge base</small><b>Vector store</b>.
- Model chip: <div class="bk-model on"><b>Claude</b><small>anthropic.claude-…</small></div> — a shelf of 4–6 chips
  (Anthropic, Amazon Nova, Meta Llama, Mistral, DeepSeek, OpenAI); the request goes to ONE, swapping = only modelId.
- Request / response card (sizes itself to the payload: never set its width): <div class="bk-req"><div class="hd"><i>POST</i>/model/{modelId}/converse</div>
  <div class="bk-json"></div></div> then mhJson(card.querySelector('.bk-json'), `…json…`, tl, at) reveals the payload
  line by line (returns the line spans: add class 'hl' to highlight one on its word). Response header: .hd.res <i>200</i>.
- Token meter: <div class="bk-meter"><small>usage</small><div class="row">inputTokens<b id="ti">0</b></div>
  <div class="row">outputTokens<b id="to">0</b></div><div class="cost">≈ $0.0042</div></div> — roll with mhCount.
- RAG pieces: <div class="bk-chunk"><small>chunk 14 · policy.pdf</small>Hospitalisation is covered…</div> (.hit when
  retrieved) and <span class="bk-vec">[0.12, -0.48, 0.91, …]</span> for an embedding.
- Guardrail: <div class="bk-shield block"><i data-icon="shield"></i><b>GUARDRAIL_INTERVENED</b></div>
  (no .block + shield-check + <b>NONE</b> when it passes).
- Moving request: path = mhWire(svg, x1,y1,x2,y2) then mhPacket(tl, path, 'Converse', at, 1.2) (cls 'res' back).
Accurate facts to use (never invent field names, prices or numbers):
- Runtime endpoint bedrock-runtime.<region>.amazonaws.com. Converse API: POST /model/{modelId}/converse, body
  {"messages":[{"role":"user","content":[{"text":"…"}]}],"system":[{"text":"…"}],"inferenceConfig":{"maxTokens":512,
  "temperature":0.2}}; response {"output":{"message":{"role":"assistant","content":[{"text":"…"}]}},
  "stopReason":"end_turn","usage":{"inputTokens":…,"outputTokens":…,"totalTokens":…},"metrics":{"latencyMs":…}}.
  ConverseStream streams the same. InvokeModel sends the provider's own body format (Converse is the unified one).
- boto3: client = boto3.client("bedrock-runtime", region_name="ap-south-1"); client.converse(modelId=…,
  messages=[…], inferenceConfig={…}). Access is IAM: an action like "bedrock:InvokeModel" on a model ARN.
- Knowledge Bases: S3 documents → chunked → embedded (an embeddings model) → stored in a vector store → Retrieve
  or RetrieveAndGenerate (bedrock-agent-runtime) returns the answer with citations to the source chunks.
- Guardrails: content filters, denied topics, word filters, sensitive-information (PII) masking/blocking, contextual
  grounding check; ApplyGuardrail with "source":"INPUT"|"OUTPUT" returns "action":"NONE"|"GUARDRAIL_INTERVENED".
- Agents: InvokeAgent (agentId, agentAliasId, sessionId, inputText) — the agent plans, calls action groups (tools)
  and knowledge bases, and returns a trace of its steps. AgentCore is the newer platform for running agents.
- Data: prompts and outputs are not used to train the base models and are not shared with model providers;
  encrypted in transit and at rest; private connectivity with VPC endpoints (PrivateLink).
- Cost: priced per input and output token, per model and region; batch inference for jobs that can wait.
Signature moves: a request card typing its real JSON, flying inside the account wall to bedrock-runtime and on to ONE
model chip while the rest stay grey; the response flying back with usage counting up; one line of code where only
modelId changes and a different chip lights; a PDF splitting into chunks that become vectors; the shield catching a
phone number and the payload showing "•••• masked"."""

BEDROCK_PLANNER = """## KIT: Amazon Bedrock
Plan concrete Bedrock mechanics, not generic boxes: real request/response payloads (Converse API JSON), the model
shelf with modelId swaps, the account wall with services inside it, token usage counting, Knowledge Base chunks and
vectors, the guardrail intervening, the agent's steps. Name the exact API/field in the shot prompt (Converse,
modelId, inferenceConfig, usage.inputTokens, RetrieveAndGenerate, GUARDRAIL_INTERVENED, InvokeAgent)."""

KITS = {
    "bedrock": {"label": "Amazon Bedrock", "doc": BEDROCK_DOC, "planner": BEDROCK_PLANNER},
}


def kit_of(project) -> str | None:
    from app.services.style.defaults import series_of

    k = series_of(getattr(project, "name", None)).get("kit") or (
        ((getattr(project, "direction", None) or {}) if project is not None else {}).get("kit")
    )  # a series always wears its kit (decision #201)
    return k if k in KITS else None


def css(project) -> str:
    k = kit_of(project)
    return (KITS_DIR / f"{k}.css").read_text("utf-8") if k else ""


def scene_doc(project) -> str:
    k = kit_of(project)
    return "\n\n" + KITS[k]["doc"] if k else ""


def planner_doc(project) -> str:
    k = kit_of(project)
    return "\n\n" + KITS[k]["planner"] if k else ""
