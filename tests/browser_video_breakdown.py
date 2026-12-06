"""Synthetic 24-shot import, local/video choices, group editing and child handoff."""
# Standalone browser validation. See docs/browser-validation.md. Environment: CHROMIUM_BIN, POOH_TEST_CJK_FONT.
import json
import os
from pathlib import Path
import sys
import time

from playwright.sync_api import sync_playwright


url, source, out, native, simulation, *expected_path = sys.argv[1:]
source, out, native, simulation = Path(source), Path(out), native=='1', simulation=='1'
expected = json.loads(Path(expected_path[0]).read_text()) if expected_path else None
record_path = out/'run-record.json'
record=json.loads(record_path.read_text())


def save(**values):
    record.update(values)
    record_path.write_text(json.dumps(record,ensure_ascii=False,indent=2))


def accuracy(doc):
    shots = doc['shots']
    starts = [float(s['start']) for s in shots[1:]]
    tol=2/doc['fps']
    matched = sum(any(abs(t-c)<=tol for c in starts) for t in range(1,24))
    labels=[min(2,int((s['start']+s['end'])/16)) for s in shots]
    groups={s['group'] for s in shots}
    purity=sum(max(sum(s['group']==g and n==label for s,n in zip(shots,labels)) for label in range(3))
               for g in groups)/len(shots)
    pairs=[((a['group']==b['group'])==(labels[i]==labels[j]))
           for i,a in enumerate(shots) for j,b in enumerate(shots[:i])]
    return dict(detected_shots=len(shots), detected_cuts=len(starts),expected_cuts=23,
        matching_cuts=matched, cut_precision=matched/max(1,len(starts)),cut_recall=matched/23,
        groups=len(groups),location_purity=purity,pairwise_group_accuracy=sum(pairs)/len(pairs),
        possible_jumps=[s['start'] for s in shots if s['jump']=='possible'])


try:
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_BIN'],
                                   args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=browser.new_page(viewport={'width':1440,'height':1050})
        page.set_default_timeout(45000)
        page.on('pageerror',lambda error: print('Page error:',error,flush=True))
        font=Path(os.environ.get('POOH_TEST_CJK_FONT', ''))
        if font.exists():
            page.route('**/acceptance-font.otf',lambda r:r.fulfill(path=str(font),content_type='font/otf') if font.is_file() else r.fulfill(status=404))
        page.goto(url+'/',wait_until='domcontentloaded')
        page.wait_for_function('!!state.token && window.poohImportDialog && window.poohVideoBreakdown')
        if font.exists():
            page.add_style_tag(content="@font-face{font-family:TestHan;src:url('/acceptance-font.otf')}body{--p-font:TestHan,sans-serif}button,input,select,textarea{font-family:TestHan,sans-serif!important}")
            page.evaluate("document.fonts.load('14px TestHan')")
        page.evaluate("""is_transition=>{localStorage.setItem('pooh-lang','zh');poohI18n.set('zh');
            if (!is_transition) localStorage.setItem('pooh-video-breakdown-settings',JSON.stringify({threshold:.10}));
            window.poohHome?.hide();poohImportDialog.open();}""", bool(expected))
        page.locator('#import-files').set_input_files(str(source))
        page.locator('#import-dialog .imp-step input:checked:not(:disabled)').first.evaluate(
            '(node)=>node.click()',timeout=3000) if page.locator('#import-dialog .imp-step input:checked:not(:disabled)').count() else None
        page.locator('#import-dialog [data-act=import]').click()
        modal=page.locator('.video-breakdown-dialog')
        modal.get_by_role('button',name='拆解（推荐）',exact=True).wait_for()
        assert modal.get_by_role('button',name='整段导入',exact=True).is_visible()
        modal.get_by_role('button',name='只取一段',exact=True).click()
        assert modal.get_by_label('片段起点').is_visible()
        page.screenshot(path=str(out/'import-options.png'))
        setup=page.evaluate("""()=>({
          gpuEnabled:typeof poohGpu?.enhance==='function',
          exec:state.boot.execution_enabled
        })""")
        if simulation:
            marker=page.request.get(url+'/test-breakdown-simulated')
            assert marker.ok and marker.json()['simulated'] is True
        if native or simulation:
            assert setup['exec'], 'Native acceptance requires an enabled Codex connection'
        checkbox=modal.locator('input[type=checkbox]')
        assert checkbox.is_checked(),'Organizer checkbox defaults to checked'
        if checkbox.is_enabled() and not (native or simulation):
            checkbox.uncheck()
        assert 'gpt-6.2-astra' in modal.inner_text() and 'medium' in modal.inner_text()
        with page.expect_response(lambda r:r.url.endswith('/breakdown') and r.request.method=='POST') as opening:
            modal.get_by_role('button',name='拆解（推荐）',exact=True).click()
        doc=opening.value.json()
        assert opening.value.ok,doc
        mod=page.locator('.video-breakdown-dialog')
        mod.locator('.breakdown-group article').first.wait_for()
        if expected:
            assert opening.value.request.post_data_json['agent'] is False
            assert doc['settings']['threshold']==.20
            assert all(b['state']=='pending' for b in doc['batches'])
            transitions=[shot for shot in doc['shots'] if shot.get('transition')]
            desired=[c for c in expected['cuts'] if c['kind']!='hard_cut']
            assert len(transitions)==len(desired),transitions
            for i,(shot,truth) in enumerate(zip(transitions,desired),1):
                kind=truth['kind']
                assert shot['transition']['kind']==kind
                assert abs(round(shot['start']*doc['fps'])-truth['frame'])<=2
                assert shot['transition_hint']=='possible_scene_or_time_change'
                tag=mod.locator(f'[data-shot="{shot["id"]}"] [data-transition="{kind}"]')
                tag.scroll_into_view_if_needed()
                assert ('叠化' if kind=='cross_dissolve' else '淡出淡入') in tag.inner_text()
                assert tag.locator('..').locator('..').get_by_text('可能换场或换了时段').is_visible()
                page.screenshot(path=str(out/f'transition-{i}.png'))
            if doc.get('scenes'):
                scene=mod.locator('.breakdown-group .breakdown-scene').first
                scene.scroll_into_view_if_needed()
                assert scene.get_by_role('heading',name='场次',exact=False).is_visible()
                assert scene.locator('[data-shot]').count()>1
                assert mod.get_by_text('已整理 0 /',exact=False).first.is_visible()
                page.screenshot(path=str(out/'scene-hierarchy.png'))
            save(status='done', stage='transitions verified',
                 scene_count=len(doc.get('scenes',[])), feature_backend=doc.get('feature_backend'), hard_cuts=sum(s['hard_cut'] for s in doc['shots']),
                 transitions=[s['transition'] for s in transitions], fps=doc['fps'],
                 detector_version=doc['detector_version'], inspection_seconds=doc['elapsed_seconds'],
                 paid_calls=0)
            browser.close()
            sys.exit(0)
        assert len(doc['shots'])>=20 and doc['locations']==3
        pid, vid=opening.value.url.split('/projects/')[1].split('/breakdown')[0].split('/videos/')
        def inspection():
            return page.evaluate("path=>api(path)",f'/api/projects/{pid}/videos/{vid}/inspection')
        save(stage='shot list',project_id=pid,video_id=vid,local=accuracy(doc),inspection_seconds=doc['elapsed_seconds'])
        page.screenshot(path=str(out/'local-groups.png'))
        if simulation:
            mod.get_by_role('button',name='暂停整理').click()
            mod.get_by_text('已整理 8 / 24 个镜头',exact=True).wait_for(timeout=30000)
            page.screenshot(path=str(out/'paused-progress.png'))
            first=inspection()
            assert [b['state'] for b in first['batches']]==['done','pending','pending']
            assert first['batches'][0]['model']=='gpt-6.2-astra'
            assert first['batches'][0]['effort']=='medium'
            mod.get_by_role('button',name='自动整理设置',exact=True).click()
            preferences=page.get_by_role('dialog').filter(has=page.get_by_role('heading',name='自动整理设置'))
            preferences.get_by_label('整理模型').fill('gpt-fixture-alternative')
            preferences.get_by_label('推理强度').select_option('high')
            preferences.get_by_role('button',name='保存',exact=True).click()
            preferences.wait_for(state='detached')
            mod.get_by_text('gpt-fixture-alternative',exact=False).first.wait_for()
            mod.get_by_role('button',name='继续整理').click()
            retry=mod.get_by_role('button',name='批次 2 · 重试整理',exact=True)
            retry.wait_for(timeout=30000)
            mod.get_by_text('已整理 16 / 24 个镜头',exact=True).wait_for(timeout=30000)
            page.screenshot(path=str(out/'retry-progress.png'))
            retry.click()
            mod.get_by_text('已整理 24 / 24 个镜头',exact=True).wait_for(timeout=30000)
            batches=inspection()['batches']
            assert [b['state'] for b in batches]==['done']*3
            assert [(b['model'],b['effort'],b['timeout_seconds']) for b in batches]==[
                ('gpt-6.2-astra','medium',420),
                ('gpt-fixture-alternative','high',720),
                ('gpt-fixture-alternative','high',720)]
            calls=page.request.get(url+'/test-breakdown-simulated?project='+pid).json()['calls']
            assert calls==[1,9,17,9],calls
            mod.get_by_role('button',name='批次 2 · 撤销整理',exact=True).click()
            mod.get_by_text('已整理 16 / 24 个镜头',exact=True).wait_for()
            save(agent_pause_retry_undo=True,simulated_calls=calls)
        if native:
            mod.get_by_text(f'已整理 {len(doc["shots"])} / {len(doc["shots"])} 个镜头',exact=True).wait_for(timeout=450000)
            organized=inspection()
            assert [b['state'] for b in organized['batches']]==['done']
            save(stage='agent complete',agent=accuracy(organized),agent_batches=[
                {k:b[k] for k in ('state','start','stop','seconds','model','effort','timeout_seconds','model_seconds')} for b in organized['batches']])
            page.screenshot(path=str(out/'agent-groups.png'))
            mod.get_by_role('button',name='批次 1 · 撤销整理',exact=True).click()
            mod.get_by_text(f'已整理 0 / {len(doc["shots"])} 个镜头',exact=True).wait_for()
            save(agent_undo_verified=True)
        # Insert a provisional split and repair it using the draggable group heading.
        group=mod.locator('.breakdown-group').first
        group.locator('article').nth(1).get_by_role('button',name='从此镜头拆组').click()
        split=mod.locator('.breakdown-group[data-group^=manual-]')
        split.wait_for()
        split.locator('h3').drag_to(group.locator('header'))
        split.wait_for(state='detached')
        assert mod.locator('.breakdown-group').count()==3
        page.screenshot(path=str(out/'after-merge.png'))
        group.get_by_role('button',name='选择这一组').click()
        assert mod.get_by_text('默认只取第一个时段。',exact=False).is_visible()
        with page.expect_response(lambda r:r.url.endswith('/segment') and r.request.method=='POST',timeout=120000) as clipped:
            mod.get_by_role('button',name='用这些建模').click()
        child=clipped.value.json()
        assert clipped.value.ok,child
        origin=child['project']['source_segment']
        assert origin['project_id']==pid and origin['ranges']==[[0,4]] and origin['shots']==[1,2,3,4],origin
        save(stage='clip created',child_project=child['project']['id'],origin=origin)
        page.wait_for_function('id=>state.project?.id===id',arg=child['project']['id'])
        save(stage='opened source segment')
        link=page.locator('#video-breakdown-project a')
        page.evaluate("document.querySelector('.entry-continue')?.click()")
        link.wait_for(state='visible')
        assert '来自原视频' in link.text_content() and '00:00:04.00' in link.text_content()

        page.screenshot(path=str(out/'child-project.png'))
        save(status='done',stage='complete',child_project=child['project']['id'],
             origin=origin,merged_provisional_split=True,sections_verified=3)
        browser.close()
except Exception as exc:
    save(status='failed',error=str(exc))
    raise
