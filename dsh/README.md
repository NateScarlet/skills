# DSH skills

Skills for DeepSeek Harness (DSH). The Skills CLI does not support DSH, so these skills are not installed by `pnpx skills add NateScarlet/skills`.

## Install

### Install everything with the script

From the repository root:

```powershell
./scripts/install.ps1
```

The script installs every skill in this repository: regular skills through the Skills CLI, and each skill under `dsh/` as a junction in `~/.dsh/skills`.

### Install manually

Clone the repository and copy the skills into the DSH skills directory:

```powershell
git clone https://github.com/NateScarlet/skills.git
New-Item -ItemType Directory -Force "$HOME/.dsh/skills" | Out-Null
Copy-Item -Recurse -Force "skills/dsh/*" "$HOME/.dsh/skills/"
```

## Skills

| Skill | What it does |
| --- | --- |
| `dsh-sandbox` | Diagnoses and works around DSH sandbox restrictions when a command fails only inside a DSH session. |
