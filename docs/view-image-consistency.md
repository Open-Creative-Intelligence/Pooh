# Established appearance across views

The image workflow defaults to strict layout. Moderate and loose remain explicit choices. The generation node previews colour IDs by default; its pills select previews, while a separate disclosure chooses the controls sent to the model.

Adoption records aligned depth, camera, object masks and generated-image crops in the task. Historical tasks without depth/IDs remain adoptable, with an explicit unavailable-evidence marker. Design cards are scene-hash scoped and matched to visible object labels. Manual crops can establish an object without adopting the entire image. Unadopted automatic cards are only used when that exact result is explicitly selected as a temporary design.

`view_image_look.py` back-projects target depth to geometry and samples accepted source views with source-depth occlusion checks. Source angle and resolution decide overlapping coverage. Unknown surfaces remain transparent. Moving actors at a different source time use cards rather than static world-space projection. Manual redesign supersedes previous evidence for that object. Deselecting a card excludes the object's other adopted-view cards as well. Projection exclusion has its own key.

Layout controls retain camera and placement priority. Established appearance then overrides identity details, source colour, setting, style and text direction. Each transported design card has an explicit object/image/panel instruction. The existing logical-input and five-attachment budgets still apply; omitted cards are recorded, not silently claimed as sent. Important architecture, people and props precede decorative/background cards.

Batch generation defaults to waiting after a result for adoption or explicit temporary-design selection. The automatic mode uses the preceding successful result as temporary evidence. Each following frame is prepared and reviewed again with that evidence, then generated with its new confirmed hash. Failed frames remain failed and later frames continue. Cancelling stops further submissions; retries require an explicit action.

Colour histogram distance and projected-edge overlap are warning heuristics, not semantic validation. Paint texture, lighting, disocclusion and mismatch between generated and model silhouettes can cause false positives. An ID mask cannot independently prove the number of generated door posts. Unsupported shape/part checks remain unverified. Projection transfers appearance onto the existing geometry; it does not reconstruct new geometry invented by the image model.


Regional colour checks compare upper/lower/left/right object-mask halves with the same relative halves of the design card. A part distance above .46 warns independently of the whole-object .55 threshold. A warning opens quick edit with that part intersected with the object-ID mask. Old results are rechecked in responses without overwriting their historical records; same-camera, same-scene established evidence can be reused.

## 中文

采用生成图后，工作台从对齐的色块、深度和机位保留可见物体的外观证据。新机位使用外观卡和覆盖可见表面的投影。活动对象在不同时间以外观卡为参考，未覆盖区域保持透明。可手动裁剪、换用或排除指定对象的外观证据。

多帧可以等待采用后继续，也可以用上一张成功结果作为临时设定。颜色直方图和轮廓匹配用于提示异常，光线、遮挡、笔触和白模误差都可能影响判断。区域提示可以带着相关掩码打开快速修改。
