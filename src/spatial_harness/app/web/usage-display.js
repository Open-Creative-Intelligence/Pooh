/* Provider-reported counts only; missing measurements are not zero. */
function usageCount(value) { return Number.isSafeInteger(value) && value >= 0 ? value.toLocaleString('en-US') : '未报告'; }
function usageSummary(u) {
 const cost = u.billing_status==='chatgpt_plan_not_api_billing'?'ChatGPT 套餐用量（无 API 金额账单）':Number.isFinite(u.estimated_cost_usd) ? '模型费估算 $'+u.estimated_cost_usd.toFixed(4)+(Number.isFinite(u.estimated_cost_upper_usd)?'–$'+u.estimated_cost_upper_usd.toFixed(4):'')+'（非账单）' : '费用未知（用量或价格不完整）';
 return `${usageCount(u.call_count)} 次请求 · 输入 ${usageCount(u.input_tokens)} / 输出 ${usageCount(u.output_tokens)} tokens · ${cost}${u.usage_complete?'':' · 用量可能不完整'} · 不含 Blender 算力`;
}
function usageBreakdown(u) {
 return `普通输入 ${usageCount(u.normal_input_tokens)} · 缓存命中输入 ${usageCount(u.cached_input_tokens)} · 缓存写入 ${usageCount(u.cache_write_input_tokens)} · 文本输出 ${usageCount(u.text_output_tokens)} · 推理 ${usageCount(u.reasoning_tokens)}（已包含在输出总数中，不重复相加）。缓存命中由服务商决定。`;
}
if (typeof module !== 'undefined') module.exports = {usageCount,usageSummary,usageBreakdown};

function liveCostSummary(u,active=false){
 if(u?.billing_status==='chatgpt_plan_not_api_billing')return 'ChatGPT 套餐用量 · 输入 '+usageCount(u.input_tokens)+' / 输出 '+usageCount(u.output_tokens)+' tokens';
 if(!u||!Number.isFinite(u.estimated_cost_usd)||u.estimated_cost_usd<0)return '本次模型费用：暂无法完整计价';
 const upper=u.estimated_cost_upper_usd;
 return '本次模型费估算：$'+u.estimated_cost_usd.toFixed(4)+(Number.isFinite(upper)&&upper>u.estimated_cost_usd?'–$'+upper.toFixed(4):'')+'（非账单）'+(active?' · 随用量返回更新':u.usage_complete?'':' · 用量可能不完整');
}
if(typeof module!=='undefined')module.exports.liveCostSummary=liveCostSummary;
