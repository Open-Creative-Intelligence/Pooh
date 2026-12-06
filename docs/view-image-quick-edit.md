# Quick edits of generated frames

Result cards open a mask editor with brush, rectangle, object-ID selection and eraser tools. Masks use the current result's pixel grid; object selection resamples the retained ID map with nearest-neighbour interpolation. Region instructions, undo, reference chips, version selection, a comparison slider and the documented keyboard shortcuts stay inside the edit dialog.

`view_image_edit.py` copies and verifies frozen evidence from the parent task. It never calls snapshot capture or automatic source-frame selection. The current result becomes image 1 and the aligned edit mask image 2. Existing relevant identity/expression/design/setting references and manually selected sources are included by role. Style references remain mandatory when present. Accepted design cards visible to this frozen shot can also be selected from retained project evidence; this does not render a new projection. Reference sheets keep the total at five attachments.

A locked edit with one to three regions and at most 200 instruction characters uses a deterministic template, writes its plan and SHA-256, and submits on the user's Quick regenerate action. Larger or unlocked edits, and Full review, use the existing review and explicit confirmation path. An intentional edit can override the named design attribute inside its mask; other established attributes and all areas outside the mask remain binding.

Each edit is a separate task with root/parent/result provenance and copied input hashes. Another variant copies the exact reviewed plan and inputs, preserving the plan hash. A request ID prevents duplicate submissions. Quick jobs queue serially behind active work, expose their queue position, and retain terminal failures/cancellations. There is no automatic retry. Adoption chooses one version of the family; the UI updates existing camera covers and storyboard selection. Deleting an unadopted version hides it with an audit tombstone while retaining files needed by descendant versions.

Result timing separates queue, model generation and review. The editor reports per-version time and family averages. Outside-mask mean absolute RGB difference is measured on a result resized to the edit base. It is not forced to zero: the image service receives an instruction mask and can still alter unmasked pixels. Raw results are retained without outside compositing. Mask boundaries, small faces, missing identity/expression evidence and light changes remain limitations.

Region warnings preselect the intersection of the object mask and the affected area. The editor can reuse a retained projection when the camera and scene match. Version cards show queue and generation time.

## 中文

结果卡可以打开快速修改。用笔刷、矩形、物体掩码或橡皮圈出区域，并填写区域说明。编辑复用当前结果和已冻结的证据，并保留来源、掩码及版本关系。

锁定区域、区域数及说明长度符合快速流程时，界面提供快速重出。其余改动继续使用完整核对和确认流程。输出可能影响掩码外像素，比较滑块可用于核对。
