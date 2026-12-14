# LLM Inference Calculator

[llm-inference-calculator](https://github.com/alexziskind1/llm-inference-calculator) is a React/Vite web tool that estimates the hardware needed to run an LLM in inference mode — required VRAM, system RAM, on-disk model size and GPU count from model size, quantization, context length and KV-cache settings.

The role clones the repository into `{{ composition_root }}/src` and builds the image from the upstream Dockerfile on every deploy. It is a static client — all state lives in the browser — so the composition keeps no data and its ZFS dataset uses `policy: none`. It listens on port 80, exposed via Traefik at `llmcalc.{{ domainname_infra }}`.

## Variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `llm_inference_calculator_repo_url` | `https://github.com/alexziskind1/llm-inference-calculator.git` | Source repository |
| `llm_inference_calculator_repo_version` | `main` | Branch/tag checked out |

## Deploy

Runs on storage.

```bash
ansible-playbook playbooks/hosts/server-64gb-storage/core.yaml --tags composition -e target_composition=llm-inference-calculator
```

## DNS

Registers subdomain: `llmcalc`
