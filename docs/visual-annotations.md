# Full-frame visual annotations

Open a project and select **批注** in the scene toolbar. The editor freezes the full
3D view and its camera/time. Choose an existing full source image from the dropdown,
then draw boxes or arrows. Arrow ends identify the target. Numbered annotations each
have an editable note. Select a row before moving or deleting it. Confirm attaches
the annotations to the next feedback submission; it does not invoke a model.

The normal Generate action submits the full-view contact sheet, original reference
IDs, normalized annotation coordinates, notes and frozen camera in
`mark.visual_annotations`. Original image files are reused without cropping or
replacement; the Agent can inspect their full resolution via its reference catalog.
The contact sheet is a scaled visual overview, not a replacement for those files.
No 3D hit or depth is fabricated from a screen arrow. Existing selected-object scope
remains in effect. The instruction asks the Agent to resolve each numbered target
against original images and report ambiguous or unresolved targets.

Drafts are kept in this browser tab and keyed by project and version. Reloading the
page discards unsubmitted drafts. Cancel leaves the previously confirmed draft
unchanged. A successfully saved feedback clears its draft. A session supports 12
annotations on one frozen 3D view and up to four original images, bounded by the
existing 5 MB feedback image limit. Drawings cannot yet span multiple separately
captured 3D viewpoints in one submission. No automatic SAM segmentation is implied.

Verification: offline geometry helper tests; temporary workbench persistence test;
headless browser interaction for boxes/arrows/source images, movement, cancellation,
project-version isolation and payload construction. No paid model call is used.

The source-image button **批注原图 · 框 / 箭头** opens this same editor on the
currently displayed full original. It no longer starts the legacy crop-card flow.
For video input it pauses and records a complete frame with source timestamp,
reusing an existing reference at the same video/time when available. The older
explicit reference-panel drag-detail tool remains a separate placement operation.

After confirmation, the generation composer shows **已附加 N 条批注** and numbered
source/description rows. **查看／编辑** reopens the confirmed draft, and **移除全部**
removes it from the next submission. Changing project/version refreshes this summary;
successful feedback saving clears it. Editing the overall instruction remains separate.


## 直接在原图对照中批注

打开“原图对照”后，左侧原图直接覆盖箭头/框选层，默认箭头。不再通过独立弹窗选择原图、确认一次才能附加。画完即可写说明，自动进入本次修改摘要；可删除或收起说明框。浏览模式让出指针，定位入口仍可打开原有点/框物体提示。3D 完整画面和跨图片批注的详细编辑弹窗继续保留。

坐标相对 object-fit:contain 后真正可见的完整图片区域归一化，留白不计入坐标。视频开始画标注时暂停并冻结完整帧、机位及时间，完成笔画后才保存或复用帧参考；播放/跳转后不把旧批注画在新帧上。图片沿用已有 reference_id；没有额外上传或裁剪。批注画面保存期间阻止提交生成，避免丢失尚未完成的证据。

草稿仍按项目和版本隔离，刷新前需提交才能持久保存在反馈中。打开对照、画标注和写说明不会调用生成模型。

## 原图定位和物体提示

在「原图对照」切到「浏览」后，点已配准的原图可以在右侧标出命中的模型表面。
选中右侧模型表面也可以在左侧原图显示对应位置。缺少标定、被遮挡或没有命中时，
可能无法显示对应点。先核对高亮位置，再提交修改。

有配准信息时，「定位」也可以打开物体提示。用正点包含目标、负点排除干扰，
还可以加框。点和框会随下一次提交交给 Agent。标记时不会启动分割或生成。
