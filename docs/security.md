# Security notes

## Threat model (summary)

- Prompt injection attempting to bypass RAG or call tools
- Cross-user conversation / candidate record leakage
- Document poisoning / superseded notifications
- Cloud LLM exfiltration (explicitly forbidden by RFP)
- SSRF via tool destinations (tools are allowlisted fixtures only in v1)

## Controls implemented in this skeleton

- Mandatory retrieval before generation
- Tool Gateway: schema, role, subject==resource, allowlist, audit
- Output citation validation against evidence pack
- Public vs authenticated ACL on chunks
- Conversation subject isolation in store
- Settings deny-list for public cloud LLM hosts

## OPA

Example Rego: `security/opa/tool_policy.rego`. Wire to a sidecar/policy service in production; Python `DefaultPolicyEngine` mirrors the same rules for the local demo.
