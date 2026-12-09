# models/ —— 本地模型本体（仓内相对定位）

本目录放本地四件套模型本体：判同塔（tower/）、FT-9A 填卡器在役包（fill/）、
判同交叉席＋质检闸（judge/、gate/）。一切定位走**仓内相对路径**（相对仓根），
仓外绝对路径从此非法——装载面守卫拒载点名（指纹清单 core/law/model-assets.toml）。

**进 git 规则**：大件不入 git（.gitignore 整段忽略＋白名单反排除小件）；进 git 界＝
字节数 ≤16MB 且属文本/词表/小 onnx——界住 core/law/model-assets.toml 的 [model] 段。
进 git 的是指纹清单（每件字节数＋sha256＋冻结来历）；`sih models verify` 一眼对表。

**多 worktree 共享**：大件不进 git，新 worktree 里本目录大件缺席——设
`SIH_MODELS_ROOT=/path/to/主检出根` 指向已备齐大件的主检出即可共享（装载校验按
sha256 验货，同字节即同件；解释器路径仍走 env/配置形态，不强制仓内）。
