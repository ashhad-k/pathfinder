"""What the code talks to outside itself: storage, databases, queues, email, sign-in, secrets, AI and other APIs.

Found from imports, client calls and infrastructure files. Nothing is executed and no model is involved, so every row
is a pattern match: it says which file names a service and which operations appear there, not what runs in production.
"""
import collections, os, re

KINDS = [('storage', 'File storage'), ('database', 'Databases'), ('cache', 'Caches'), ('queue', 'Queues and events'), ('email', 'Email and messages'),
         ('auth', 'Sign-in and identity'), ('secrets', 'Keys and secrets'), ('ai', 'AI models'), ('payments', 'Payments'), ('search', 'Search and vectors'),
         ('compute', 'Compute and delivery'), ('monitoring', 'Monitoring'), ('http', 'Other APIs'), ('other', 'Other services')]

# AWS service name (SDK v3 client suffix or boto3 name) -> (id, kind, title)
AWS = {
    's3': ('aws-s3', 'storage', 'Amazon S3'), 's3-control': ('aws-s3', 'storage', 'Amazon S3'),
    'dynamodb': ('aws-dynamodb', 'database', 'DynamoDB'), 'dynamodb-streams': ('aws-dynamodb', 'database', 'DynamoDB'),
    'rds-data': ('aws-rds', 'database', 'Amazon RDS'), 'rds': ('aws-rds', 'database', 'Amazon RDS'),
    'elasticache': ('aws-elasticache', 'cache', 'ElastiCache'),
    'sqs': ('aws-sqs', 'queue', 'Amazon SQS'), 'sns': ('aws-sns', 'queue', 'Amazon SNS'), 'eventbridge': ('aws-eventbridge', 'queue', 'EventBridge'),
    'events': ('aws-eventbridge', 'queue', 'EventBridge'), 'scheduler': ('aws-scheduler', 'queue', 'EventBridge Scheduler'), 'kinesis': ('aws-kinesis', 'queue', 'Kinesis'),
    'ses': ('aws-ses', 'email', 'Amazon SES'), 'sesv2': ('aws-ses', 'email', 'Amazon SES'), 'pinpoint': ('aws-pinpoint', 'email', 'Pinpoint'),
    'cognito-identity-provider': ('aws-cognito', 'auth', 'Amazon Cognito'), 'cognito-identity': ('aws-cognito', 'auth', 'Amazon Cognito'), 'cognito-idp': ('aws-cognito', 'auth', 'Amazon Cognito'),
    'sts': ('aws-sts', 'auth', 'AWS STS'), 'iam': ('aws-iam', 'auth', 'AWS IAM'),
    'kms': ('aws-kms', 'secrets', 'AWS KMS'), 'secrets-manager': ('aws-secrets', 'secrets', 'Secrets Manager'), 'secretsmanager': ('aws-secrets', 'secrets', 'Secrets Manager'),
    'ssm': ('aws-ssm', 'secrets', 'Parameter Store'),
    'bedrock-runtime': ('aws-bedrock', 'ai', 'Amazon Bedrock'), 'bedrock': ('aws-bedrock', 'ai', 'Amazon Bedrock'), 'bedrock-agent-runtime': ('aws-bedrock', 'ai', 'Amazon Bedrock'),
    'textract': ('aws-textract', 'ai', 'Textract'), 'comprehend': ('aws-comprehend', 'ai', 'Comprehend'), 'rekognition': ('aws-rekognition', 'ai', 'Rekognition'),
    'transcribe': ('aws-transcribe', 'ai', 'Transcribe'), 'translate': ('aws-translate', 'ai', 'Translate'), 'sagemaker-runtime': ('aws-sagemaker', 'ai', 'SageMaker'),
    'lambda': ('aws-lambda', 'compute', 'AWS Lambda'), 'sfn': ('aws-sfn', 'compute', 'Step Functions'), 'stepfunctions': ('aws-sfn', 'compute', 'Step Functions'),
    'cloudfront': ('aws-cloudfront', 'compute', 'CloudFront'), 'apigatewaymanagementapi': ('aws-apigw', 'compute', 'API Gateway'), 'ecs': ('aws-ecs', 'compute', 'Amazon ECS'),
    'cloudwatch': ('aws-cloudwatch', 'monitoring', 'CloudWatch'), 'cloudwatch-logs': ('aws-cloudwatch', 'monitoring', 'CloudWatch'), 'logs': ('aws-cloudwatch', 'monitoring', 'CloudWatch'),
    'opensearch': ('aws-opensearch', 'search', 'OpenSearch'), 'opensearchserverless': ('aws-opensearch', 'search', 'OpenSearch'),
}
# package or module (regex on the import source) -> (id, kind, title)
PKG = [
    (r'^(pg|pg-promise|pg-pool|postgres|@neondatabase/serverless|@vercel/postgres|psycopg2?|psycopg_pool|asyncpg|@electric-sql/pglite)$', ('postgres', 'database', 'PostgreSQL')),
    (r'^(mysql2?|pymysql|MySQLdb|aiomysql)$', ('mysql', 'database', 'MySQL')), (r'^(sqlite3|better-sqlite3|aiosqlite)$', ('sqlite', 'database', 'SQLite')),
    (r'^(mongoose|mongodb|pymongo|motor)$', ('mongodb', 'database', 'MongoDB')), (r'^(@prisma/client|prisma)$', ('db-prisma', 'database', 'Database, through Prisma')),
    (r'^sqlalchemy(\.|$)', ('db-sqlalchemy', 'database', 'Database, through SQLAlchemy')), (r'^django\.db(\.|$)', ('db-django', 'database', 'Database, through the Django ORM')),
    (r'^(knex|drizzle-orm|typeorm|sequelize|kysely|@mikro-orm/core|peewee|tortoise)(/|\.|$)', ('db-orm', 'database', 'Database, through a query library')),
    (r'^@supabase/', ('supabase', 'database', 'Supabase')), (r'^(firebase-admin|@google-cloud/firestore|firebase)(/|$)', ('firebase', 'database', 'Firebase')),
    (r'^(redis|ioredis|@upstash/redis|aioredis|pymemcache|memcached)$|^django\.core\.cache', ('redis', 'cache', 'Redis or cache')),
    (r'^(bullmq|bull|celery|kombu|rq|dramatiq)(\.|$)', ('jobs', 'queue', 'Background job queue')), (r'^(kafkajs|confluent_kafka|aiokafka|kafka)(\.|$)', ('kafka', 'queue', 'Kafka')),
    (r'^(amqplib|pika|aio_pika)$', ('rabbitmq', 'queue', 'RabbitMQ')),
    (r'^(nodemailer|smtplib|aiosmtplib)$|^django\.core\.mail', ('smtp', 'email', 'Email over SMTP')), (r'^(@sendgrid/mail|sendgrid)$', ('sendgrid', 'email', 'SendGrid')),
    (r'^(resend|postmark|mailgun(\.js)?|mailgun-js)$', ('mail-api', 'email', 'Email API')), (r'^twilio$', ('twilio', 'email', 'Twilio')),
    (r'^aws-jwt-verify$', ('aws-cognito', 'auth', 'Amazon Cognito')), (r'^(@auth0/|auth0)', ('auth0', 'auth', 'Auth0')), (r'^(@clerk/|clerk)', ('clerk', 'auth', 'Clerk')),
    (r'^(next-auth|@auth/)', ('authjs', 'auth', 'Auth.js')), (r'^(google-auth-library|google\.oauth2|google\.auth)(\.|$)', ('google-auth', 'auth', 'Google sign-in')),
    (r'^openai(\.|$)', ('openai', 'ai', 'OpenAI')), (r'^(@anthropic-ai/sdk|anthropic)(\.|$)', ('anthropic', 'ai', 'Anthropic')),
    (r'^(@google/generative-ai|google\.generativeai|vertexai)(\.|$)', ('google-ai', 'ai', 'Google AI')), (r'^(cohere|cohere-ai|mistralai)$', ('ai-api', 'ai', 'AI model API')),
    (r'^(stripe|@stripe/)', ('stripe', 'payments', 'Stripe')), (r'^(braintree|@paypal/|paypalrestsdk)', ('payments', 'payments', 'Payment provider')),
    (r'^faiss$', ('faiss', 'search', 'FAISS vector index')), (r'^(@opensearch-project/opensearch|opensearchpy|opensearch_py)', ('aws-opensearch', 'search', 'OpenSearch')),
    (r'^(@elastic/elasticsearch|elasticsearch)(\.|$)', ('elasticsearch', 'search', 'Elasticsearch')), (r'^(@pinecone-database/|pinecone|chromadb|weaviate|qdrant_client)', ('vector', 'search', 'Vector database')),
    (r'^(@sentry/|sentry_sdk)', ('sentry', 'monitoring', 'Sentry')), (r'^(dd-trace|datadog|ddtrace|newrelic)(\.|$)', ('apm', 'monitoring', 'Performance monitoring')),
    (r'^(posthog-js|posthog-node|posthog|mixpanel|@segment/)', ('analytics', 'monitoring', 'Product analytics')),
    (r'^(@google-cloud/storage|google\.cloud\.storage)', ('gcs', 'storage', 'Google Cloud Storage')), (r'^(@azure/storage-blob|azure\.storage\.blob)', ('azure-blob', 'storage', 'Azure Blob Storage')),
    (r'^(storages|django_storages)(\.|$)', ('file-storage', 'storage', 'File storage backend')),
]
PKG = [(re.compile(rx), v) for rx, v in PKG]
READ = re.compile(r'^(get|list|head|describe|query|scan|select|download|batchget|batch_get|search|fetch|receive|read|admin_get|adminget|admin_list|adminlist|initiate|verify|decrypt|generate_presigned|check)', re.I)
SETTING = re.compile(r'(?:process\.env|import\.meta\.env|\benv|os\.environ(?:\.get)?|os\.getenv|settings|config)[\.\[\(]\s*[\'"]?([A-Z][A-Z0-9_]{3,})')
# a setting name is listed under a service only when the name itself points at that kind of service; values are never read
SETKIND = {'storage': r'BUCKET|S3_|_S3|STORAGE', 'database': r'DATABASE|(^|_)DB(_|$)|POSTGRES|(^|_)PG|MYSQL|MONGO|TABLE', 'cache': r'REDIS|CACHE|MEMCACHE',
           'queue': r'QUEUE|TOPIC|SQS|SNS|BROKER|KAFKA|EVENT_BUS', 'email': r'(^|_)SES(_|$)|MAIL|SENDER|SMTP|FROM_ADDRESS|FROM_EMAIL', 'auth': r'COGNITO|POOL_ID|CLIENT_ID|USER_POOL|AUTH0|OAUTH|GOOGLE_CLIENT',
           'secrets': r'KMS|KEY_ID|KEY_ARN|SECRET_(ARN|ID|NAME)|SECRETS?_MANAGER', 'ai': r'MODEL|OPENAI|BEDROCK|ANTHROPIC|GEMINI|LLM', 'search': r'FAISS|PINECONE|OPENSEARCH|ELASTIC|INDEX_NAME|VECTOR',
           'monitoring': r'SENTRY|DSN|LOG_GROUP|DATADOG', 'payments': r'STRIPE|PAYPAL', 'compute': r'LAMBDA|ECS_|CLOUDFRONT|FUNCTION_NAME'}
SETKIND = {k: re.compile(v) for k, v in SETKIND.items()}
# infrastructure constructs -> service id (None: declared but not a service node of its own)
CDK = {'Bucket': 'aws-s3', 'Table': 'aws-dynamodb', 'TableV2': 'aws-dynamodb', 'Queue': 'aws-sqs', 'Topic': 'aws-sns', 'EventBus': 'aws-eventbridge', 'Rule': 'aws-eventbridge',
       'Function': 'aws-lambda', 'NodejsFunction': 'aws-lambda', 'PythonFunction': 'aws-lambda', 'DockerImageFunction': 'aws-lambda', 'StateMachine': 'aws-sfn',
       'UserPool': 'aws-cognito', 'UserPoolClient': 'aws-cognito', 'IdentityPool': 'aws-cognito', 'Key': 'aws-kms', 'Secret': 'aws-secrets', 'StringParameter': 'aws-ssm',
       'DatabaseInstance': 'aws-rds', 'DatabaseCluster': 'aws-rds', 'ServerlessCluster': 'aws-rds', 'DatabaseProxy': 'aws-rds', 'CfnDBCluster': 'aws-rds',
       'Distribution': 'aws-cloudfront', 'RestApi': 'aws-apigw', 'HttpApi': 'aws-apigw', 'WebSocketApi': 'aws-apigw', 'LambdaRestApi': 'aws-apigw',
       'LogGroup': 'aws-cloudwatch', 'Alarm': 'aws-cloudwatch', 'Dashboard': 'aws-cloudwatch', 'CfnCacheCluster': 'aws-elasticache', 'Domain': 'aws-opensearch',
       'EmailIdentity': 'aws-ses', 'ConfigurationSet': 'aws-ses', 'Cluster': 'aws-ecs', 'FargateService': 'aws-ecs', 'Vpc': 'aws-vpc', 'HostedZone': 'aws-route53', 'Certificate': 'aws-acm', 'WebAcl': 'aws-waf', 'CfnWebACL': 'aws-waf'}
EXTRA = {'aws-apigw': ('compute', 'API Gateway'), 'aws-vpc': ('compute', 'Private network (VPC)'), 'aws-route53': ('compute', 'Route 53 DNS'), 'aws-acm': ('secrets', 'TLS certificates'),
         'aws-waf': ('compute', 'Web firewall'), 'aws-ecs': ('compute', 'Amazon ECS')}
TF = [(r'^s3_bucket', 'aws-s3'), (r'^dynamodb_table', 'aws-dynamodb'), (r'^sqs_queue', 'aws-sqs'), (r'^sns_topic', 'aws-sns'), (r'^lambda_function', 'aws-lambda'),
      (r'^(db_instance|rds_cluster|db_proxy)', 'aws-rds'), (r'^cognito_user_pool', 'aws-cognito'), (r'^kms_key', 'aws-kms'), (r'^secretsmanager_secret$', 'aws-secrets'),
      (r'^ssm_parameter', 'aws-ssm'), (r'^cloudfront_distribution', 'aws-cloudfront'), (r'^(api_gateway|apigatewayv2)', 'aws-apigw'), (r'^elasticache', 'aws-elasticache'),
      (r'^cloudwatch', 'aws-cloudwatch'), (r'^(cloudwatch_event|scheduler)', 'aws-eventbridge'), (r'^sfn_state_machine', 'aws-sfn'), (r'^(ses|sesv2)', 'aws-ses'),
      (r'^opensearch', 'aws-opensearch'), (r'^ecs_', 'aws-ecs'), (r'^vpc$', 'aws-vpc')]
CFN = {'S3::Bucket': 'aws-s3', 'DynamoDB::Table': 'aws-dynamodb', 'SQS::Queue': 'aws-sqs', 'SNS::Topic': 'aws-sns', 'Lambda::Function': 'aws-lambda', 'Serverless::Function': 'aws-lambda',
       'RDS::DBInstance': 'aws-rds', 'RDS::DBCluster': 'aws-rds', 'Cognito::UserPool': 'aws-cognito', 'KMS::Key': 'aws-kms', 'SecretsManager::Secret': 'aws-secrets',
       'CloudFront::Distribution': 'aws-cloudfront', 'ApiGateway::RestApi': 'aws-apigw', 'Serverless::Api': 'aws-apigw', 'Serverless::HttpApi': 'aws-apigw',
       'StepFunctions::StateMachine': 'aws-sfn', 'Events::Rule': 'aws-eventbridge', 'Serverless::SimpleTable': 'aws-dynamodb', 'ElastiCache::CacheCluster': 'aws-elasticache'}
SKIP = {'node_modules', '.git', 'dist', 'build', 'vendor', '.venv', 'venv', '__pycache__', 'cdk.out', '.next', 'target', '.terraform', 'coverage', '__MACOSX', '.svelte-kit'}
HOSTSKIP = re.compile(r'localhost|127\.0\.0\.1|0\.0\.0\.0|example\.(com|org)|w3\.org|schemas?\.|json-schema|\$\{|^[\d.:]+$')


def _read(repo, p):
    try:
        with open(os.path.join(repo, p), encoding='utf-8', errors='ignore') as fh: return fh.read()
    except OSError: return ''


def _ln(text, pos): return text.count('\n', 0, pos) + 1


def _rw(op): return 'r' if READ.match(op.replace('Admin', '').replace('admin_', '')) else 'w'


def detect(snap, repo):
    """Return {'kinds': [...], 'list': [service, ...]} and attach nothing else. Each service:
    {id, kind, name, files: [{p, n, ops: [[name, 'r'|'w', line], ...]}], env: [...], decl: [[what, name, file, line], ...], tables: n}"""
    nodes = snap['modules']['nodes']; S = {}

    def svc(spec):
        sid, kind, name = spec
        return S.setdefault(sid, {'id': sid, 'kind': kind, 'name': name, 'files': {}, 'env': set(), 'decl': []})

    def use(spec, p, op=None, line=0, rw=None):
        f = svc(spec)['files'].setdefault(p, {'p': p, 'ops': [], 'seen': set()})
        if op and (op, line) not in f['seen'] and len(f['ops']) < 40: f['seen'].add((op, line)); f['ops'].append([op, rw or _rw(op), line])

    for n in nodes:
        p = n['p']; py = p.endswith('.py')
        if not p.endswith(('.py', '.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.svelte', '.vue', '.rb', '.go', '.java', '.cs')): continue
        text = _read(repo, p)
        if not text: continue
        test = bool(re.search(r'(^|/)(tests?|__tests__|spec)/|\.(test|spec)\.|(^|/)test_', p))
        here = set()
        if py:
            for m in re.finditer(r'^\s*(?:from\s+([\w.]+)\s+import|import\s+([\w.]+))', text, re.M):
                src = m.group(1) or m.group(2)
                for rx, spec in PKG:
                    if rx.search(src): use(spec, p); here.add(spec[0]); break
            clients = {}
            for m in re.finditer(r'(?:([\w.]+)\s*=\s*)?(?:boto3|session|self\.session|aioboto3\.Session\(\))\.(?:client|resource)\(\s*[\'"]([\w-]+)[\'"]', text):
                spec = AWS.get(m.group(2)) or ('aws-' + m.group(2), 'other', 'AWS ' + m.group(2))
                use(spec, p); here.add(spec[0])
                if m.group(1): clients[m.group(1).split('.')[-1]] = spec
            for var, spec in clients.items():
                for m in re.finditer(r'\b(?:self\.)?' + re.escape(var) + r'\.([a-z_]+)\(', text):
                    if m.group(1) not in ('get_paginator', 'get_waiter', 'meta', 'exceptions', 'close'): use(spec, p, m.group(1), _ln(text, m.start()))
        else:
            cmd = {}
            for m in re.finditer(r'(?:import\s+(?:type\s+)?(?:\{([^}]*)\}|[\w*\s,]+?)\s+from\s+|require\(\s*|import\(\s*|import\s+)[\'"]([^\'"]+)[\'"]', text):
                src = m.group(2); spec = None
                a = re.match(r'^@aws-sdk/(?:client|lib)-([\w-]+)$', src)
                if a: spec = AWS.get(a.group(1)) or ('aws-' + a.group(1), 'other', 'AWS ' + a.group(1))
                elif src.startswith('@aws-sdk/s3-') or src == '@aws-sdk/lib-storage': spec = AWS['s3']
                else:
                    for rx, sp in PKG:
                        if rx.search(src): spec = sp; break
                if not spec: continue
                use(spec, p); here.add(spec[0])
                for name in re.findall(r'\b(\w+Command)\b', m.group(1) or ''): cmd[name] = spec
                if 'getSignedUrl' in (m.group(1) or ''): cmd['getSignedUrl'] = spec
            for m in re.finditer(r'new\s+(\w+Command)\s*\(', text):
                if m.group(1) in cmd: use(cmd[m.group(1)], p, m.group(1)[:-7], _ln(text, m.start()))
            for m in re.finditer(r'\bgetSignedUrl\s*\(', text):
                if 'getSignedUrl' in cmd: use(cmd['getSignedUrl'], p, 'presigned link', _ln(text, m.start()), 'r')
        if not test:
            for m in re.finditer(r'(?:fetch|axios(?:\.\w+)?|requests\.\w+|httpx\.\w+|got(?:\.\w+)?|ky(?:\.\w+)?)\(\s*[`\'"]https?://([^/`\'"\s?#]+)', text):
                host = m.group(1).lower()
                if not HOSTSKIP.search(host): use(('http-' + host, 'http', host), p, 'request', _ln(text, m.start()), 'w')
        if here:
            names = {m.group(1) for m in SETTING.finditer(text)}
            for sid in here:
                rx = SETKIND.get(S[sid]['kind'])
                if rx: S[sid]['env'].update(n for n in names if rx.search(n))
        for sid in here:
            if test and sid in S and p in S[sid]['files']: S[sid]['files'][p]['test'] = 1

    # tables found by the table facts belong to the database that file talks to, or to "the database" when only one is in use
    facts = (snap.get('facts') or {}).get('files') or {}; dbs = [s for s in S.values() if s['kind'] == 'database' and not s['id'].startswith('aws-dynamo')]
    if facts and any(f.get('t') for f in facts.values()):
        main = max(dbs, key=lambda s: len(s['files'])) if dbs else svc(('database', 'database', 'Database'))
        tables = set()
        for p, f in facts.items():
            for t in f.get('t') or []:
                tables.add(t[0]); use((main['id'], main['kind'], main['name']), p, t[0], t[2] if len(t) > 2 and isinstance(t[2], int) else 0, 'w' if 'w' in str(t[1]) else 'r')
        main['tables'] = len(tables)

    # infrastructure files: what is declared, whether or not the scan covers that folder
    for root, dirs, fs in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for f in fs:
            p = os.path.relpath(os.path.join(root, f), repo).replace(os.sep, '/'); found = []
            if f.endswith('.tf'):
                text = _read(repo, p)
                for m in re.finditer(r'resource\s+"aws_(\w+)"\s+"([\w-]+)"', text):
                    sid = next((s for rx, s in TF if re.search(rx, m.group(1))), None)
                    if sid: found.append((sid, m.group(1).replace('_', ' '), m.group(2), _ln(text, m.start())))
            elif f.endswith(('.ts', '.py', '.js')) and os.path.getsize(os.path.join(root, f)) < 400000:
                text = _read(repo, p)
                if 'aws-cdk-lib' in text or 'aws_cdk' in text or '@aws-cdk/' in text:
                    for m in re.finditer(r'(?:new\s+)?(?:[\w.]+\.)?(\w+)\(\s*(?:this|self|scope|stack)\s*,\s*[`\'"]([^`\'"]{1,80})[`\'"]', text):
                        if m.group(1) in CDK: found.append((CDK[m.group(1)], m.group(1), m.group(2), _ln(text, m.start())))
            elif f.endswith(('.yml', '.yaml', '.json')) and re.search(r'template|serverless|cloudformation|sam|stack', f, re.I) and os.path.getsize(os.path.join(root, f)) < 600000:
                text = _read(repo, p)
                if 'AWS::' in text:
                    for m in re.finditer(r'^[ \t]{0,6}["\']?([A-Za-z][\w]*)["\']?\s*:\s*\{?\s*\n?\s*["\']?Type["\']?\s*:\s*["\']?AWS::(\w+::\w+)', text, re.M):
                        if m.group(2) in CFN: found.append((CFN[m.group(2)], m.group(2).split('::')[1], m.group(1), _ln(text, m.start())))
            for sid, what, name, line in found:
                spec = next((v for v in AWS.values() if v[0] == sid), None) or ((sid,) + EXTRA[sid] if sid in EXTRA else (sid, 'other', sid))
                s = svc(spec)
                if len(s['decl']) < 60: s['decl'].append([what, name, p, line])

    out = []
    for s in S.values():
        fl = []
        for f in s['files'].values():
            f.pop('seen', None); f['ops'].sort(key=lambda o: o[2]); f['n'] = len(f['ops']); f['ops'] = f['ops'][:14]; fl.append(f)
        fl.sort(key=lambda f: (f.get('test', 0), -f['n'], f['p']))
        s['files'] = fl; s['env'] = sorted(s['env'])[:16]
        if fl or s['decl']: out.append(s)
    order = {k: i for i, (k, _) in enumerate(KINDS)}
    out.sort(key=lambda s: (order.get(s['kind'], 99), -len(s['files']), s['name']))
    return {'kinds': [[k, t] for k, t in KINDS if any(s['kind'] == k for s in out)], 'list': out}


def report(sv):
    L = sv.get('list') or []
    if not L: return 'Services: none found (no storage, database, queue, email or API client is imported).'
    used = sum(1 for s in L if s['files']); decl = sum(len(s['decl']) for s in L)
    return f"Services: {len(L)} found ({used} called from code, {decl} resources declared in infrastructure files): " + ', '.join(s['name'] for s in L[:10]) + (' ...' if len(L) > 10 else '')
