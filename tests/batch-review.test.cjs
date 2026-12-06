const assert = require('node:assert/strict');
const {test} = require('node:test');
let candidatePin, candidateStatus, adoptCandidate;
test.before(async () => {
  ({candidatePin, candidateStatus, adoptCandidate} = await import('../src/spatial_harness/app/web/batch-review.js'));
});

function fixture() {
  const job = {id: 'chosen', status: 'review', base_version: 'original', candidate_digest: 'paired-files', candidate: 'scene.glb'};
  return {project: {version: job.base_version}, jobs: [{...job, id: 'another-round'}, job]};
}

test('publishes only the chosen round, regardless of list order', async () => {
  const detail = fixture(), pin = candidatePin(detail.jobs[1]), sent = [];
  await adoptCandidate(pin, async () => detail, async id => {
    sent.push(id);
    return {id, status: 'accepted'};
  });
  assert.deepEqual(sent, ['chosen']);
});

test('stale versions, changed files, scope failures, retired rounds and motion repairs are excluded', async () => {
  const changes = [
    detail => {detail.project.version = 'new-base';},
    detail => {detail.jobs[1].candidate_digest = 'replaced-files';},
    detail => {detail.jobs[1].scope_validation = {status: 'failed'};},
    detail => {detail.jobs[1].status = 'continued';},
    detail => {detail.jobs[1].motion_repair_only = true;},
    detail => {detail.jobs[0].status = 'running';},
    detail => {detail.project.archived = true;},
    detail => {detail.jobs.pop();},
  ];
  for (const change of changes) {
    const detail = fixture(), pin = candidatePin(detail.jobs[1]);
    change(detail);
    assert.notEqual(candidateStatus(detail, pin), '待采用');
    let sent = false;
    await assert.rejects(adoptCandidate(pin, async () => detail, async () => {sent = true;}));
    assert.equal(sent, false);
  }
});

test('a lost response after acceptance and subsequent retries never republish', async () => {
  const detail = fixture(), job = detail.jobs[1], pin = candidatePin(job);
  let sends = 0;
  const post = async () => {
    sends++;
    job.status = 'accepted';
    detail.project.version = 'published';
    throw new Error('connection interrupted');
  };
  await adoptCandidate(pin, async () => detail, post);
  await adoptCandidate(pin, async () => detail, post);
  assert.equal(sends, 1);
});

test('an ordinary server rejection remains a failure and can be retried explicitly', async () => {
  const detail = fixture(), pin = candidatePin(detail.jobs[1]);
  await assert.rejects(adoptCandidate(pin, async () => detail, async () => {throw new Error('候选无法发布');}), /无法发布/);
  assert.equal(candidateStatus(detail, pin), '待采用');
});
