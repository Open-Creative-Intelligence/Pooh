const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const context = {module: {exports: {}}};
vm.runInNewContext(fs.readFileSync(__dirname + '/../src/spatial_harness/app/web/project-groups.js', 'utf8'), context);
const {groupProjects} = context.module.exports;
const projects = [
  {id: 'old', title: 'Study v1', project_series: 'study', created_at: 1},
  {id: 'new', title: 'Study v2', project_series: 'study', created_at: 2},
  {id: 'a', title: 'Independent', created_at: 0},
  {id: 'b', title: 'Independent', created_at: 0},
];
const original = JSON.stringify(projects);
const groups = groupProjects(projects);
assert.equal(groups.length, 3);
assert.equal(groups[0].current.id, 'new');
assert.equal(groups[0].history[0].id, 'old');
assert.equal(groupProjects(projects, 'V1')[0].current.id, 'old');
assert.equal(JSON.stringify(projects), original);
assert.equal(groupProjects(projects.map(({project_series, ...project}) => project)).length, 4);
assert.equal(groupProjects([
  {...projects[0], project_series: 'first'}, {...projects[1], project_series: 'second'},
]).length, 2);
assert.equal(groupProjects([
  {...projects[0], project_series: 'a'}, projects[2],
]).length, 2, 'A series ID must not collide with an independent project ID');
assert.equal(groupProjects([...projects, {
  id: 'pinned', title: 'Pinned', created_at: -1, pinned: true,
}])[0].current.id, 'pinned');
console.log('Project groups: explicit series, independent titles, search, pinning and immutable inputs');
