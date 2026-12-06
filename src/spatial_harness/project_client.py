"""Desktop adapter to the workbench API; no independent runner or file writes."""
import argparse
import json
import re
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Workbench redirects are not allowed')


class ProjectClient:
    def __init__(self, url='http://127.0.0.1:8765', transport=None):
        parsed = urlsplit(url)
        if (parsed.scheme != 'http' or parsed.hostname not in {'127.0.0.1', 'localhost', '::1'}
                or parsed.username or parsed.password or parsed.path not in {'', '/'}
                or parsed.query or parsed.fragment):
            raise ValueError('Use the local workbench URL or a local forwarded port')
        self.url = url.rstrip('/')
        self.transport = transport
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    @staticmethod
    def identifier(value):
        if not re.fullmatch('[a-f0-9]{32}', value):
            raise ValueError('Invalid project, feedback or job identifier')
        return value

    def request(self, method, path, data=None):
        headers = {}
        if method != 'GET':
            # The token stays in memory and is never printed or persisted.
            headers['x-workbench-token'] = self.request('GET', '/api/bootstrap')['token']
            headers['Content-Type'] = 'application/json'
        if self.transport:
            response = self.transport.request(method, path, json=data, headers=headers)
            if response.status_code >= 400:
                raise ValueError(response.text)
            return response.json()
        raw = None if data is None else json.dumps(data).encode()
        try:
            with self.opener.open(Request(self.url + path, data=raw, headers=headers, method=method), timeout=60) as response:
                return json.load(response)
        except HTTPError as exc:
            raise ValueError(exc.read().decode()[:2000]) from None

    def projects(self):
        return [{'id': p['id'], 'title': p.get('title'), 'version': p.get('version')}
                for p in self.request('GET', '/api/bootstrap')['projects']]

    def detail(self, project):
        return self.request('GET', '/api/projects/' + self.identifier(project))

    def submit(self, project, feedback, engine, backend, model=None, effort=None):
        # Reuse an existing annotation verbatim: originals, camera, scope and version.
        data = {'feedback_id': self.identifier(feedback), 'engine': engine, 'backend': backend}
        if effort is not None:
            data['codex_effort'] = effort
        if model is not None:
            data['codex_model'] = model
        return self.request('POST', '/api/projects/' + self.identifier(project) + '/jobs', data)

    def answer(self, project, job, text):
        return self.request('POST', '/api/projects/' + self.identifier(project) + '/jobs/' +
                            self.identifier(job), {'action': 'answer', 'text': text})


def summary(detail):
    p = detail['project']
    return {'project_id': p['id'], 'title': p.get('title'), 'version': p.get('version'),
            'model': p.get('model'),
            'feedback': [{k: f.get(k) for k in ('id', 'version', 'instruction')} for f in detail['feedback']],
            'jobs': [{k: j.get(k) for k in ('id', 'feedback_id', 'base_version', 'engine', 'backend',
                     'model', 'codex_effort', 'status', 'message', 'candidate', 'diagnosis')} for j in detail['jobs']]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8765')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('projects')
    status = sub.add_parser('status'); status.add_argument('project')
    submit = sub.add_parser('submit'); submit.add_argument('project'); submit.add_argument('feedback')
    submit.add_argument('--engine', choices=['codex', 'opencode'], required=True)
    submit.add_argument('--backend', required=True); submit.add_argument('--model'); submit.add_argument('--effort')
    answer = sub.add_parser('answer'); answer.add_argument('project'); answer.add_argument('job'); answer.add_argument('text')
    args = parser.parse_args(); client = ProjectClient(args.url)
    try:
        if args.command == 'projects': result = client.projects()
        elif args.command == 'status': result = summary(client.detail(args.project))
        elif args.command == 'submit':
            job = client.submit(args.project, args.feedback, args.engine, args.backend, args.model, args.effort)
            result = {k: job.get(k) for k in ('id', 'status', 'base_version', 'message')}
        else: result = client.answer(args.project, args.job, args.text)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError) as exc:
        parser.exit(1, str(exc) + '\n')


if __name__ == '__main__':
    main()
