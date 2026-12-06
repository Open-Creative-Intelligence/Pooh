# 输入素材细节 → 当前项目局部编辑

该交互复用原项目 feedback/jobs/candidate/accept 链路，不建立新项目、不在拖放时调用模型。

## 使用

- 图片输入：原图直接显示在左侧，点击“框选画面细节”并框选；多张图片通过左侧下拉框切换。无需打开“输入素材”。
- 视频输入：点击左侧视频上方“框选画面细节”，冻结当前画面并框选；保存整帧为项目参考图，卡片展示所选区域。
- 框选完成后即可填写要求生成，选区会自动提交，包含原帧与时间，不要求三维放置；保存中拒绝提交以免丢失选区。
- 可选：拖动卡片图片到右侧白模，也可点击“点选 3D 放置”再点目标。选择“修改已有物体”或“添加新物体”。
- 已放置的参考可逐个移除；填写修改要求后点击生成。未连接模型时仅保存反馈；结果进入当前项目待确认候选，接受后成为新版本。
- 当前候选预览期间先接受或返回当前版本，再提交新的编辑。源图最多 32 张，每次反馈最多 8 个区域。

“输入素材”仅保留为上传、管理和校准的辅助入口。视频项目默认显示同步原视频；没有视频的项目显示输入图片。

每个待提交位置以编号标记，并在细节卡片中保留缩略图、目标和时间。命中点按世界坐标投影，空白区域仅标记屏幕意图（深度未知）。动画标记仅在放置时刻显示，点击“查看位置”回到该时刻；切换项目/版本隔离草稿。生成提交前可逐项移除，草稿当前仅保存在网页内存，刷新会丢失。

## 建模精细度

建模精细度滑块从 0 到 100，默认 50。连接模型后，松开已改动的滑块会按当前选择
提交一次细化，生成新的候选供你检查。数值表示希望达到的细节，现有模型要在采用候选后才会更新。

## 数据与边界

`mark.reference_regions` 保存源图 ID、归一化矩形、说明和 placement。服务器从项目参考图读取 source_video，不接受客户端伪造来源。
新视频截图的 timestamp_basis 区分 presented_frame_pts 与 browser_current_time；后者不是精确帧编号。参考帧时间与 placement.scene_time_seconds 分开保存。

placement 绑定 scene_version、intent、命中方式、视线、屏幕位置和可选目标对象/世界点。点坐标由 glTF Y-up 转为 Blender `(x,-z,y)`。
左右对照使用实际渲染视口换算命中坐标，拒绝左侧视频及视口外位置。图片/视频按 contain 显示区域换算框选，屏幕黑边不作为图像坐标。

surface_hit 是用户放置意图，不代表源图结构已恢复；screen_ray 仅提供视线，深度未知。修改模式必须命中对象；添加模式的支撑面不授权修改支撑物。
edit_context 将 refine 目标纳入可编辑范围；仅 add 时已有物体仍受保护。Skill 根据原图、相机、可靠点云/深度进一步判断比例、深度、接触和遮挡。
矩形框选不等于自动 SAM 分割，不会在拖放后即时生成网格，也未声称任意细节重建质量通过。

## Validation

- Run `python scripts/check.py` for the offline Python and frontend checks. Record the current commit, environment, skips, and failures with the result.
- Use [the source-details browser check](../tests/browser_source_details_smoke.py) for photo selection, native drag/drop, same-project feedback, and video timestamp/placement checks. It requires Playwright/Chromium, `--fixture-dir` containing `scene.glb` and `scene.png`, and `--video`. Point `--url` at a disposable workbench with execution disabled; see [browser validation](browser-validation.md).
- Run [the Blender edit-context check](../tests/blender_edit_context_smoke.py) with `BLENDER_BIN` configured to check successive edits, latest-state reads, and rejection of changes to protected objects. It creates a temporary workspace and does not call a model.
- Keep run logs and screenshots outside the repository. Passing these mechanism checks does not establish the quality of a candidate's reconstruction.
