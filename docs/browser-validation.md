# Browser validation / 浏览器验证

`scripts/check.py` runs Python unit tests and frontend Node tests. The standalone
`tests/browser_*` scripts are opt-in and need a browser and appropriate fixtures.
Keep fixtures, screenshots and run records outside the repository.

Use a disposable workbench and set `POOH_PLATFORM_URL` to its reachable URL.
For tests that copy projects, set `SPATIAL_NEW_PROJECT_STORAGE` to the workbench's
test storage. Python browser scripts use Playwright and `CHROMIUM_BIN`. Set
`NODE_BIN` if Node is outside PATH. `POOH_TEST_CJK_FONT` is an optional local font
file. The browser uses system fallback fonts when it is unset.
The director timing test starts its own loopback workbench with synthetic fixtures
and a simulated Codex bridge. It does not require POOH_PLATFORM_URL.

| Workflow | Platform command arguments |
| --- | --- |
| Blocks on copies | `--blocks-project PROJECT_DIR ... --out DIR` |
| Phone pairing using synthetic evidence | `--phone --out DIR` |
| Source animation and director edit timing on a disposable site | `--director-timing --out DIR` |
| MiniMax sign-in, cancellation and model selection with an offline CLI peer | `--agent-login --out DIR` |
| Photo colors with Blender and a disposable workbench | `--reference-materials --out DIR` |
| Image canvas with simulated model calls | `--view-image-canvas PROJECT --out DIR` |
| Frame list with simulated model calls | `--frame-list PROJECT --out DIR` |
| Quick edit with simulated model calls | `--view-image-quick-edit PROJECT --out DIR` |
| Video breakdown | `--video-breakdown VIDEO --out DIR` |
| Whole-video organization with connected account | `--breakdown-full VIDEO --out DIR` |
| Experimental location verification | `--location-verify PROJECT VIDEO_ID --out DIR` |

Pass these arguments to `python scripts/platform_run.py`. See its help for
optional modes. Use a new output directory for each run. Native organization
and image requests use the connected account. Use test projects and retain the
run record for each attempt.

## Scene viewer controls

For the standalone scene viewer smoke test, start a disposable workbench with
`--no-agent-execution` and pass a test GLB and source image.

```sh
python tests/browser_studio_smoke.py --url http://127.0.0.1:8766 \
  --model /absolute/path/fixture.glb --image /absolute/path/source.jpg
```

`scripts/check.py` 默认只运行 Python 单元测试和 Node 前端测试。浏览器验收需要独立的
测试工作台、Playwright、Chromium 和相应测试素材。按上表用 `scripts/platform_run.py`
启动。环境变量、素材、运行记录及截图应保存在仓库之外。模拟出图的测试使用浏览器测试替身。

## Portable image fixtures

Consistency and quick-edit checks take an explicitly selected fixture. Set `POOH_TEST_OBJECT_LABEL` to the exact unique label of a visible object. Native quick-edit checks also require `POOH_TEST_PERSON_LABEL` for the expression case. The checks reject missing or ambiguous targets instead of assuming a particular film, painting or named gate. Quick-edit fixtures need generated wide and close results with object ID maps; frame-list fixtures need three saved cameras and a generated result. Keep these inputs outside the repository.

Native consistency creates three images and adopts the wide result only in its fresh test copy. Native quick-edit creates two candidates without adoption. These modes consume the connected account's allowance; use them only for an authorized acceptance task. Offline and simulated checks do not establish real generation quality.

## Blender mechanism checks

The repository's [director motion smoke test](../tests/blender_director_motion_smoke.py)
uses synthetic scenes to check doorway clearance, motion and visibility. The
[native sculpt smoke test](../tests/blender_sculpt_strokes_smoke.py) checks optional
brush effects, transform restoration, protected vertices and unknown-brush rejection.
Use each script's entry-point instructions from a source checkout with Blender available.
These repository tests are not copied into a job's Skill. Record actual test results
and the Blender version; passing a mechanism check does not validate a user's candidate.
