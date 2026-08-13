import { getLLMClient, getModel } from "./llm.js";

const LANGUAGE_EXTENSIONS = {
  '.js': 'JavaScript', '.jsx': 'JavaScript', '.mjs': 'JavaScript', '.cjs': 'JavaScript',
  '.ts': 'TypeScript', '.tsx': 'TypeScript', '.mts': 'TypeScript', '.cts': 'TypeScript',
  '.py': 'Python', '.pyw': 'Python',
  '.java': 'Java',
  '.go': 'Go', '.gox': 'Go',
  '.rs': 'Rust', '.rlib': 'Rust',
  '.rb': 'Ruby',
  '.php': 'PHP',
  '.c': 'C', '.h': 'C',
  '.cpp': 'C++', '.cxx': 'C++', '.cc': 'C++', '.hpp': 'C++',
  '.cs': 'C#',
  '.swift': 'Swift',
  '.kt': 'Kotlin', '.kts': 'Kotlin',
  '.scala': 'Scala',
  '.r': 'R', '.R': 'R',
  '.lua': 'Lua',
  '.sh': 'Shell', '.bash': 'Shell', '.zsh': 'Shell',
  '.sql': 'SQL',
  '.html': 'HTML', '.htm': 'HTML',
  '.css': 'CSS', '.scss': 'SCSS', '.less': 'LESS',
  '.json': 'JSON', '.yaml': 'YAML', '.yml': 'YAML', '.toml': 'TOML',
  '.xml': 'XML',
  '.md': 'Markdown', '.markdown': 'Markdown',
};

const SYNTAX_PATTERNS = {
  JavaScript: [
    /\b(const|let|var)\s+\w+\s*=/, /=>\s*{/, /\bimport\s+.*from\s+['"]/, /module\.exports/,
    /\b(async|await)\b/, /\bnew\s+Promise\b/, /\.then\(/, /console\.(log|error|warn)/,
  ],
  TypeScript: [/:\s*(string|number|boolean|any|void|never|unknown)\b/, /interface\s+\w+/, /type\s+\w+\s*=/, /<\w+>/],
  Python: [/\bdef\s+\w+\s*\(/, /\bclass\s+\w+\s*[:\(]/, /\bimport\s+\w+/, /\bfrom\s+\w+\s+import/,
    /\bself\.\w+/, /\bprint\s*\(/, /if\s+__name__/, /@\w+/],
  Java: [/\bpublic\s+(class|interface|enum)\b/, /\bSystem\.(out|err)\./, /@Override/, /\bprivate\s+\w+\s+\w+;/],
  Go: [/\bfunc\s+(\(.*?\)\s+)?\w+\s*\(/, /\bpackage\s+\w+/, /\bimport\s+\(/, /fmt\.(Print|Scan)/, /\bgo\s+\w+/],
  Rust: [/\bfn\s+\w+\s*\(/, /\blet\s+mut\b/, /\bimpl\s+\w+/, /\bpub\s+(fn|struct|enum)\b/, /\bmacro_rules!/],
  Ruby: [/\bdef\s+\w+/, /\bend\b/, /\bclass\s+\w+/, /\brequire\s+['"]/, /\battr_(reader|writer|accessor)\b/],
  PHP: [/<\?php/, /\bfunction\s+\w+\s*\(/, /\$\w+\s*=/, /\bclass\s+\w+/, /\bpublic\s+function\b/],
  Shell: [/#!/, /\bif\s*\[/, /\bthen\b/, /\bfi\b/, /\bfor\s+\w+\s+in\b/, /\becho\s+/],
  SQL: [/\bSELECT\s+/i, /\bFROM\s+/i, /\bWHERE\s+/i, /\bINSERT\s+INTO/i, /\bUPDATE\s+\w+\s+SET/i],
  C: [/\b#include\s+[<"]/i, /\bprintf\s*\(/, /\bmalloc\s*\(/, /\bfree\s*\(/, /\bstruct\s+\w+/],
  'C++': [/\bstd::/, /\bcout\s*<</, /\btemplate\s*</, /\bclass\s+\w+\s*[:{]/],
  'C#': [/\busing\s+System/, /\bnamespace\s+\w+/, /\bpublic\s+class\b/, /\basync\s+Task\b/],
  Swift: [/\bvar\s+\w+\s*:/, /\bfunc\s+\w+/, /\bguard\s+let\b/, /\bstruct\s+\w+/, /\bclass\s+\w+/],
  Kotlin: [/\bfun\s+\w+/, /\bval\s+\w+/, /\bvar\s+\w+/, /\bdata\s+class\b/, /\bsuspend\s+fun\b/],
};

const SECURITY_PATTERNS = {
  sqlInjection: {
    patterns: [
      /(?:query|execute|exec)\s*\(\s*[`'"].*\$\{/, /\+\s*['"].*(?:SELECT|INSERT|UPDATE|DELETE)/i,
      /(?:query|execute)\s*\(\s*['"]\s*\+\s*\w+/, /\.format\s*\(\s*['"].*(?:SELECT|INSERT|UPDATE|DELETE)/i,
    ],
    severity: 'critical',
    message: 'Potential SQL injection vulnerability detected',
    suggestion: 'Use parameterized queries or prepared statements instead of string concatenation',
  },
  xss: {
    patterns: [
      /innerHTML\s*=/, /\.html\s*\(/, /document\.write\s*\(/, /\beval\s*\(/,
      /dangerouslySetInnerHTML/, /v-html\s*=/, /\[\s*innerHTML\s*\]/,
    ],
    severity: 'critical',
    message: 'Potential cross-site scripting (XSS) vulnerability',
    suggestion: 'Sanitize user input and use textContent or framework-provided escaping',
  },
  hardcodedSecrets: {
    patterns: [
      /(?:api[_-]?key|secret|password|token|auth)\s*[:=]\s*['"][A-Za-z0-9+/=_\-]{8,}/i,
      /(?:AWS|AZURE|GCP)[_-]?(?:KEY|SECRET|TOKEN)\s*[:=]\s*['"][^'"]+/i,
      /-----BEGIN\s+(?:RSA\s+)?PRIVATE\s+KEY-----/,
      /(?:sk|pk)[-_](?:live|test|dev)_[A-Za-z0-9]{20,}/,
    ],
    severity: 'critical',
    message: 'Hardcoded secret or API key detected',
    suggestion: 'Move secrets to environment variables or a secrets manager',
  },
  insecureCrypto: {
    patterns: [
      /\bmd5\b|\bsha1\b(?!.*hmac)/i, /\bDES\b(?!.*3DES)/, /\bRC4\b/, /\bBlowfish\b/,
      /Math\.random\s*\(/, /crypto\.createHash\s*\(\s*['"](?:md5|sha1)['"]\)/,
    ],
    severity: 'major',
    message: 'Use of weak or insecure cryptographic algorithm',
    suggestion: 'Use SHA-256+ or bcrypt/scrypt for password hashing; use crypto.randomBytes for randomness',
  },
  commandInjection: {
    patterns: [
      /exec\s*\(\s*['"]\s*\+/, /spawn\s*\(\s*['"]\s*\+/, /system\s*\(\s*['"]\s*\+/,
      /child_process/, /subprocess\.call\s*\(\s*\[/, /os\.system\s*\(/,
      /\$\([^)]+\)/, /`[^`]*\$\{[^}]+\}[^`]*`/,
    ],
    severity: 'critical',
    message: 'Potential command injection vulnerability',
    suggestion: 'Avoid shelling out with user input; use safe APIs or sanitize inputs rigorously',
  },
  pathTraversal: {
    patterns: [
      /\.\.\/|\.\.\\/, /path\.join\s*\(\s*.*\.\.\//, /readFile\s*\(.*\+/,
      /require\s*\(\s*.*\+/, /import\s*\(\s*.*\+/,
    ],
    severity: 'major',
    message: 'Potential path traversal vulnerability',
    suggestion: 'Validate and sanitize file paths; use path.resolve and verify the resolved path is within allowed directories',
  },
  insecureDeserialization: {
    patterns: [
      /pickle\.loads?\s*\(/, /yaml\.load\s*\([^)]*\)(?!.*Loader)/,
      /eval\s*\(\s*JSON\.parse/, /unserialize\s*\(/, /\$serialized/,
    ],
    severity: 'critical',
    message: 'Insecure deserialization detected',
    suggestion: 'Avoid deserializing untrusted data; use safe loaders (yaml.safe_load) or schema validation',
  },
};

const CODE_SMELL_PATTERNS = {
  longMethod: {
    check: (lines) => {
      const issues = [];
      let funcStart = -1;
      let funcName = '';
      let braceDepth = 0;
      for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        const funcMatch = line.match(/(?:function\s+(\w+)|(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\(|(\w+)\s*:\s*(?:async\s*)?\(|def\s+(\w+)|func\s+(\w+)|fn\s+(\w+)|fun\s+(\w+))/);
        if (funcMatch && funcStart === -1) {
          funcStart = i;
          funcName = funcMatch[1] || funcMatch[2] || funcMatch[3] || funcMatch[4] || funcMatch[5] || funcMatch[6] || funcMatch[7];
          braceDepth = 0;
        }
        if (funcStart !== -1) {
          braceDepth += (line.match(/{/g) || []).length - (line.match(/}/g) || []).length;
          if (braceDepth <= 0 && i > funcStart) {
            const length = i - funcStart + 1;
            if (length > 30) {
              issues.push({
                lineStart: funcStart + 1,
                lineEnd: i + 1,
                message: `Method '${funcName}' is ${length} lines long (threshold: 30)`,
                suggestion: `Extract sub-functions to reduce method length`,
              });
            }
            funcStart = -1;
          }
        }
      }
      return issues;
    },
    severity: 'major',
    category: 'maintainability',
  },
  deepNesting: {
    check: (lines) => {
      const issues = [];
      const nestChar = { '{': 1, '(': 1, '[': 1 };
      const closeChar = { '}': -1, ')': -1, ']': -1 };
      let depth = 0;
      let maxDepth = 0;
      let deepStart = -1;
      for (let i = 0; i < lines.length; i++) {
        for (const ch of lines[i]) {
          if (nestChar[ch]) depth++;
          if (closeChar[ch]) depth--;
          if (depth > 3 && deepStart === -1) deepStart = i;
          if (depth > maxDepth) maxDepth = depth;
        }
        if (depth <= 3 && deepStart !== -1) {
          issues.push({
            lineStart: deepStart + 1,
            lineEnd: i + 1,
            message: `Nesting depth reaches ${maxDepth} levels (threshold: 3)`,
            suggestion: 'Use early returns, extract methods, or restructure conditionals',
          });
          deepStart = -1;
          maxDepth = 0;
        }
      }
      return issues;
    },
    severity: 'major',
    category: 'maintainability',
  },
  godClass: {
    check: (lines) => {
      const issues = [];
      let classStart = -1;
      let className = '';
      let methodCount = 0;
      let braceDepth = 0;
      const funcPattern = /(?:function\s+\w+|(?:const|let|var)\s+\w+\s*=\s*(?:async\s*)?\(|(\w+)\s*:\s*(?:async\s*)?\(|def\s+\w+|func\s+\w+|fn\s+\w+|fun\s+\w+)/;
      for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        const classMatch = line.match(/(?:class\s+(\w+)|interface\s+(\w+)|type\s+(\w+))/);
        if (classMatch && classStart === -1) {
          classStart = i;
          className = classMatch[1] || classMatch[2] || classMatch[3];
          methodCount = 0;
          braceDepth = 0;
        }
        if (classStart !== -1) {
          braceDepth += (line.match(/{/g) || []).length - (line.match(/}/g) || []).length;
          if (funcPattern.test(line)) methodCount++;
          if (braceDepth <= 0 && i > classStart) {
            if (methodCount > 15) {
              issues.push({
                lineStart: classStart + 1,
                lineEnd: i + 1,
                message: `Class '${className}' has ${methodCount} methods (threshold: 15) - possible God Class`,
                suggestion: 'Split into smaller classes with single responsibilities',
              });
            }
            classStart = -1;
          }
        }
      }
      return issues;
    },
    severity: 'major',
    category: 'maintainability',
  },
  shotgunSurgery: {
    check: (lines) => {
      const issues = [];
      const fileText = lines.join('\n');
      const changedMethods = new Map();
      const methodRefs = fileText.matchAll(/(?:\.(\w+)\s*\(|->(\w+)\s*\(|::(\w+)\s*\()/g);
      for (const match of methodRefs) {
        const name = match[1] || match[2] || match[3];
        if (!changedMethods.has(name)) changedMethods.set(name, 0);
        changedMethods.set(name, changedMethods.get(name) + 1);
      }
      const hotspots = [...changedMethods.entries()].filter(([, count]) => count > 5);
      for (const [name, count] of hotspots) {
        issues.push({
          message: `Method '${name}' is called ${count} times across the file`,
          suggestion: 'Consider extracting shared logic or using a strategy pattern',
        });
      }
      return issues;
    },
    severity: 'minor',
    category: 'maintainability',
  },
  magicNumbers: {
    check: (lines) => {
      const issues = [];
      const numberPattern = /(?<!=\s*)(?<![0x[0-9a-fA-F]*])(?:\b(?!0\b|1\b|2\b|10\b)\d{3,}\b)/;
      for (let i = 0; i < lines.length; i++) {
        const line = lines[i].trim();
        if (line.startsWith('//') || line.startsWith('#') || line.startsWith('*')) continue;
        const match = line.match(numberPattern);
        if (match && !line.includes('const ') && !line.includes('let ') && !line.includes('var ')) {
          issues.push({
            lineStart: i + 1,
            lineEnd: i + 1,
            message: `Magic number ${match[0]} detected`,
            suggestion: `Extract to a named constant for clarity`,
          });
        }
      }
      return issues.slice(0, 5);
    },
    severity: 'minor',
    category: 'maintainability',
  },
};

const BEST_PRACTICES = {
  missingErrorHandling: {
    patterns: [
      /(?:fetch|axios|http\.get|http\.post)\s*\(/, /(?:readFile|writeFile|readdir)\s*\(/,
      /JSON\.parse\s*\(/, /await\s+/, /\.then\s*\(/,
    ],
    antiPatterns: [
      /(?:try|catch)\s*\{/, /\.catch\s*\(/, /error\s*=>/, /\(err\)\s*=>/,
      /#\s*error\s*handling/i,
    ],
    message: 'Missing error handling for async or I/O operation',
    suggestion: 'Wrap in try/catch or add .catch() handler',
  },
  noInputValidation: {
    patterns: [
      /(?:req\.body|req\.query|req\.params|args\[|argv\[|input)/,
      /function\s+\w+\s*\(\s*(?:req|request|input|data)\s*[,\)]/,
    ],
    antiPatterns: [
      /(?:validate|sanitize|check|assert|schema\.validate)/i,
      /(?:joi|yup|zod|ajv|ajv)/i, /typeof\s+\w+\s*[!=]==/,
    ],
    message: 'Function accepts input without validation',
    suggestion: 'Add input validation using schema validation or type checks',
  },
  missingTypes: {
    patterns: [
      /function\s+\w+\s*\([^)]*\)\s*{/,
      /:\s*any\b/,
    ],
    antiPatterns: [
      /:\s*(?:string|number|boolean|void|null|undefined|never|unknown|object)\b/,
      /interface\s+\w+/, /type\s+\w+\s*=/, /<\w+>/,
    ],
    message: 'Missing type annotations',
    suggestion: 'Add TypeScript type annotations or JSDoc type hints',
  },
  unusedImports: {
    check: (lines) => {
      const issues = [];
      const imports = [];
      for (let i = 0; i < lines.length; i++) {
        const imp = lines[i].match(/import\s+\{([^}]+)\}\s+from/);
        if (imp) {
          const names = imp[1].split(',').map(s => s.trim().split(/\s+as\s+/).pop().trim());
          for (const name of names) {
            const usages = lines.filter((l, idx) => idx !== i && l.includes(name));
            if (usages.length === 0) {
              issues.push({
                lineStart: i + 1,
                lineEnd: i + 1,
                message: `Imported '${name}' is unused`,
                suggestion: `Remove unused import '${name}'`,
              });
            }
          }
        }
      }
      return issues;
    },
    severity: 'minor',
    category: 'style',
  },
  consoleInProduction: {
    patterns: [
      /console\.(log|warn|error|debug|info)\s*\(/,
      /print\s*\(/, /puts\s/, /System\.out\.print/,
    ],
    message: 'Console/print statement found in code',
    suggestion: 'Use a proper logging framework with log levels',
  },
  todoFixme: {
    patterns: [
      /\/\/\s*(TODO|FIXME|HACK|XXX|TEMP)\b/i, /#\s*(TODO|FIXME|HACK|XXX|TEMP)\b/i,
      /\/\*\s*(TODO|FIXME|HACK|XXX|TEMP)\b/i,
    ],
    message: 'Unresolved TODO/FIXME comment found',
    suggestion: 'Address the comment or convert to a tracked issue',
  },
};

const PERFORMANCE_PATTERNS = {
  nPlusOneQuery: {
    patterns: [
      /\.forEach\s*\(\s*(?:async\s*)?\(.*\)\s*=>\s*{[^}]*await/,
      /\.map\s*\(\s*(?:async\s*)?\(.*\)\s*=>\s*{[^}]*await/,
      /for\s*\([^)]+\)\s*{[^}]*await\s+(?:db|query|fetch)/,
      /for\s+(?:const|let|var)\s+\w+\s+of[^{]*{[^}]*await/,
    ],
    message: 'Potential N+1 query pattern detected',
    suggestion: 'Batch database queries or use Promise.all() for parallel execution',
  },
  unnecessaryReRenders: {
    patterns: [
      /useState\s*\(\s*\[\s*\]\s*\)/,
      /useEffect\s*\(\s*\(\)\s*=>/,
      /componentDidMount/, /componentDidUpdate/,
    ],
    message: 'Potential unnecessary re-render pattern',
    suggestion: 'Use React.memo, useMemo, or useCallback to optimize re-renders',
  },
  memoryLeak: {
    patterns: [
      /setInterval\s*\(/, /addEventListener\s*\(\s*['"][^'"]+['"]\s*,/,
      /new\s+WeakMap|new\s+WeakSet/,
      /global\.\w+\s*=/, /process\.\w+\s*=/,
    ],
    antiPatterns: [
      /clearInterval/, /removeEventListener/,
    ],
    message: 'Potential memory leak - uncleaned resource',
    suggestion: 'Ensure cleanup in useEffect return, componentWillUnmount, or process exit handlers',
  },
  blockingSync: {
    patterns: [
      /readFileSync/, /writeFileSync/, /execSync/, /spawnSync/,
      /fs\.\w+Sync/, /child_process\.execSync/,
    ],
    message: 'Synchronous blocking operation in async context',
    suggestion: 'Use asynchronous versions (readFile, writeFile) to avoid blocking the event loop',
  },
  largePayload: {
    check: (lines) => {
      const issues = [];
      for (let i = 0; i < lines.length; i++) {
        if (lines[i].match(/(?:res\.json|JSON\.stringify)\s*\(\s*\w+(?:\.rows|\.data|\.results)?\s*\)/)) {
          issues.push({
            lineStart: i + 1,
            lineEnd: i + 1,
            message: 'Sending potentially large payload without pagination',
            suggestion: 'Add pagination, limit fields, or use streaming for large datasets',
          });
        }
      }
      return issues;
    },
    severity: 'minor',
    category: 'performance',
  },
};

const DOCUMENTATION_PATTERNS = {
  missingJSDoc: {
    check: (lines) => {
      const issues = [];
      for (let i = 0; i < lines.length; i++) {
        const funcMatch = lines[i].match(/(?:export\s+)?(?:async\s+)?function\s+(\w+)/);
        if (funcMatch) {
          const prevLine = i > 0 ? lines[i - 1].trim() : '';
          const twoPrev = i > 1 ? lines[i - 2].trim() : '';
          if (!prevLine.includes('*/') && !prevLine.includes('///') && !twoPrev.includes('*/')) {
            issues.push({
              lineStart: i + 1,
              lineEnd: i + 1,
              message: `Function '${funcMatch[1]}' is missing JSDoc documentation`,
              suggestion: `Add JSDoc with @param, @returns, and description`,
            });
          }
        }
      }
      return issues.slice(0, 10);
    },
    severity: 'minor',
    category: 'documentation',
  },
  undocumentedParams: {
    check: (lines) => {
      const issues = [];
      for (let i = 0; i < lines.length; i++) {
        const jsdocMatch = lines[i].match(/\/\*\*/);
        if (jsdocMatch && i + 1 < lines.length) {
          const nextFuncIdx = lines.slice(i + 1, i + 10).findIndex(l => l.match(/function\s+\w+|const\s+\w+\s*=/));
          if (nextFuncIdx !== -1) {
            const funcLine = lines[i + 1 + nextFuncIdx];
            const paramMatch = funcLine.match(/\(([^)]+)\)/);
            if (paramMatch) {
              const params = paramMatch[1].split(',').map(p => p.trim().split(/\s*[:=]/)[0].trim());
              const jsdocBlock = lines.slice(i, i + 10).join('\n');
              for (const param of params) {
                if (param && param !== '...' && !jsdocBlock.includes(`@param`) ) {
                  issues.push({
                    lineStart: i + 1,
                    lineEnd: i + 10,
                    message: `Parameter '${param}' is not documented in JSDoc`,
                    suggestion: `Add @param {type} ${param} - description`,
                  });
                }
              }
            }
          }
        }
      }
      return issues.slice(0, 5);
    },
    severity: 'nitpick',
    category: 'documentation',
  },
};

const REFACTORING_PATTERNS = {
  extractMethod: {
    check: (lines) => {
      const issues = [];
      let funcStart = -1;
      let funcName = '';
      let braceDepth = 0;
      for (let i = 0; i < lines.length; i++) {
        const funcMatch = lines[i].match(/(?:function\s+(\w+)|(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\()/);
        if (funcMatch && funcStart === -1) {
          funcStart = i;
          funcName = funcMatch[1] || funcMatch[2];
          braceDepth = 0;
        }
        if (funcStart !== -1) {
          braceDepth += (lines[i].match(/{/g) || []).length - (lines[i].match(/}/g) || []).length;
          if (braceDepth <= 0 && i > funcStart) {
            const length = i - funcStart + 1;
            if (length > 20) {
              const blockComments = lines.slice(funcStart, i + 1).filter(l => l.trim().startsWith('//') || l.trim().startsWith('/*'));
              if (blockComments.length >= 2) {
                issues.push({
                  lineStart: funcStart + 1,
                  lineEnd: i + 1,
                  message: `Method '${funcName}' has ${blockComments.length} comment sections suggesting logical blocks`,
                  suggestion: 'Extract each comment-delimited section into a separate method',
                });
              }
            }
            funcStart = -1;
          }
        }
      }
      return issues;
    },
    severity: 'minor',
    category: 'maintainability',
  },
  renameForClarity: {
    check: (lines) => {
      const issues = [];
      const shortNames = /\b(?:fn|cb|fn2|temp|tmp|d|e|i|j|k|n|val|res|req|ctx|obj|arr|str|num|idx|el|ref|acc|cur|prev)\b/g;
      for (let i = 0; i < lines.length; i++) {
        const line = lines[i].trim();
        if (line.startsWith('//') || line.startsWith('#') || line.startsWith('*')) continue;
        const matches = line.matchAll(shortNames);
        for (const match of matches) {
          if (match[0] === 'e' && (line.includes('catch') || line.includes('.catch'))) continue;
          if (match[0] === 'req' || match[0] === 'res' || match[0] === 'ctx') continue;
          if (line.match(new RegExp(`(?:const|let|var|function)\\s+${match[0]}\\b`))) {
            issues.push({
              lineStart: i + 1,
              lineEnd: i + 1,
              message: `Variable '${match[0]}' has a non-descriptive name`,
              suggestion: `Rename to a more descriptive name (e.g., 'userData' instead of 'd')`,
            });
          }
        }
      }
      return issues.slice(0, 5);
    },
    severity: 'nitpick',
    category: 'maintainability',
  },
  simplifyConditionals: {
    check: (lines) => {
      const issues = [];
      for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        if (line.match(/if\s*\([^)]{50,}\)/)) {
          issues.push({
            lineStart: i + 1,
            lineEnd: i + 1,
            message: 'Complex conditional detected',
            suggestion: 'Extract to a named function or use early returns to flatten logic',
          });
        }
        if (line.match(/if\s*\([^)]+\)\s*\{?\s*(if|else\s+if)/)) {
          issues.push({
            lineStart: i + 1,
            lineEnd: i + 1,
            message: 'Nested conditional detected',
            suggestion: 'Use guard clauses (early returns) or combine conditions with &&/||',
          });
        }
      }
      return issues.slice(0, 5);
    },
    severity: 'minor',
    category: 'maintainability',
  },
  duplicateCode: {
    check: (lines) => {
      const issues = [];
      const codeBlocks = new Map();
      const normalized = lines.map(l => l.replace(/\s+/g, ' ').trim()).filter(l => l.length > 20);
      for (let i = 0; i < normalized.length - 2; i++) {
        const block = normalized.slice(i, i + 3).join('\n');
        if (codeBlocks.has(block)) {
          const firstIdx = codeBlocks.get(block);
          issues.push({
            lineStart: firstIdx + 1,
            lineEnd: firstIdx + 3,
            message: `Duplicate code block at lines ${firstIdx + 1}-${firstIdx + 3} and ${i + 1}-${i + 3}`,
            suggestion: 'Extract duplicated logic into a shared function',
          });
        } else {
          codeBlocks.set(block, i);
        }
      }
      return issues.slice(0, 3);
    },
    severity: 'minor',
    category: 'maintainability',
  },
};

function detectLanguage(filename, code) {
  if (!filename && !code) return 'unknown';
  if (filename) {
    const ext = filename.match(/\.[^.]+$/);
    if (ext && LANGUAGE_EXTENSIONS[ext[0].toLowerCase()]) {
      return LANGUAGE_EXTENSIONS[ext[0].toLowerCase()];
    }
  }
  if (code) {
    let bestMatch = 'unknown';
    let bestScore = 0;
    for (const [lang, patterns] of Object.entries(SYNTAX_PATTERNS)) {
      let score = 0;
      for (const pattern of patterns) {
        const matches = code.match(new RegExp(pattern.source, 'gm'));
        if (matches) score += matches.length;
      }
      if (score > bestScore) {
        bestScore = score;
        bestMatch = lang;
      }
    }
    return bestMatch;
  }
  return 'unknown';
}

function calculateCyclomaticComplexity(lines) {
  let complexity = 1;
  const branchPatterns = [
    /\bif\s*\(/, /\belse\s+if\s*\(/, /\belse\s*\{/,
    /\bfor\s*\(/, /\bfor\s+\w+\s+of\b/, /\bfor\s+\w+\s+in\b/,
    /\bwhile\s*\(/, /\bdo\s*\{/,
    /\bcase\s+/, /\?\s*[^:]+\s*:/, /\?\./,
    /&&/, /\|\|/, /\?\?/,
    /catch\s*\(/,
    /\?.*:/,  // ternary
  ];
  for (const line of lines) {
    const trimmed = line.trim();
    if (trimmed.startsWith('//') || trimmed.startsWith('#') || trimmed.startsWith('*')) continue;
    for (const pattern of branchPatterns) {
      if (pattern.test(trimmed)) complexity++;
    }
  }
  return complexity;
}

function calculateCognitiveComplexity(lines) {
  let complexity = 0;
  let nestingLevel = 0;
  let lastNestingLevel = 0;
  const nestingStarters = [/\bif\s*\(/, /\bfor\s*\(/, /\bwhile\s*\(/, /\bcase\s+/];
  const breakers = [/\belse\s*\{/, /\belse\s+if/, /\bcatch\s*\(/, /\?\s*[^:]+\s*:/];
  for (const line of lines) {
    const trimmed = line.trim();
    if (trimmed.startsWith('//') || trimmed.startsWith('#') || trimmed.startsWith('*')) continue;
    let isNesting = false;
    for (const pattern of nestingStarters) {
      if (pattern.test(trimmed)) {
        isNesting = true;
        break;
      }
    }
    if (isNesting) {
      if (nestingLevel > lastNestingLevel) {
        complexity += nestingLevel;
      } else {
        complexity += 1;
      }
      nestingLevel++;
      lastNestingLevel = nestingLevel;
    }
    for (const pattern of breakers) {
      if (pattern.test(trimmed)) {
        complexity += 1;
      }
    }
    if (trimmed.match(/\}/)) {
      nestingLevel = Math.max(0, nestingLevel - 1);
    }
  }
  return complexity;
}

function calculateComplexity(code) {
  const lines = code.split('\n');
  const cyclomatic = calculateCyclomaticComplexity(lines);
  const cognitive = calculateCognitiveComplexity(lines);
  let grade = 'A';
  if (cyclomatic > 10 || cognitive > 15) grade = 'D';
  else if (cyclomatic > 7 || cognitive > 10) grade = 'C';
  else if (cyclomatic > 4 || cognitive > 7) grade = 'B';
  return { cyclomatic, cognitive, grade };
}

function runSecurityScan(code) {
  const issues = [];
  const lines = code.split('\n');
  for (const [ruleName, rule] of Object.entries(SECURITY_PATTERNS)) {
    for (const pattern of rule.patterns) {
      const regex = new RegExp(pattern.source, 'gi');
      for (let i = 0; i < lines.length; i++) {
        const matches = lines[i].match(regex);
        if (matches) {
          issues.push({
            rule: ruleName,
            severity: rule.severity,
            lineStart: i + 1,
            lineEnd: i + 1,
            message: rule.message,
            suggestion: rule.suggestion,
            snippet: lines[i].trim().substring(0, 100),
          });
        }
      }
    }
  }
  return issues;
}

function detectCodeSmells(code) {
  const lines = code.split('\n');
  const issues = [];
  for (const [smellName, smell] of Object.entries(CODE_SMELL_PATTERNS)) {
    if (smell.check) {
      const found = smell.check(lines);
      for (const issue of found) {
        issues.push({
          smell: smellName,
          severity: smell.severity,
          category: smell.category,
          ...issue,
        });
      }
    }
  }
  return issues;
}

function checkBestPractices(code) {
  const lines = code.split('\n');
  const issues = [];
  const fileText = code;
  for (const [ruleName, rule] of Object.entries(BEST_PRACTICES)) {
    if (rule.check) {
      const found = rule.check(lines);
      for (const issue of found) {
        issues.push({ rule: ruleName, severity: rule.severity || 'minor', category: rule.category || 'style', ...issue });
      }
      continue;
    }
    const hasMatch = rule.patterns.some(p => p.test(fileText));
    const hasAnti = rule.antiPatterns ? rule.antiPatterns.some(p => p.test(fileText)) : false;
    if (hasMatch && !hasAnti) {
      issues.push({
        rule: ruleName,
        severity: 'minor',
        category: 'best-practice',
        message: rule.message,
        suggestion: rule.suggestion,
      });
    }
  }
  return issues;
}

function analyzePerformance(code) {
  const lines = code.split('\n');
  const issues = [];
  for (const [ruleName, rule] of Object.entries(PERFORMANCE_PATTERNS)) {
    if (rule.check) {
      const found = rule.check(lines);
      for (const issue of found) {
        issues.push({ rule: ruleName, severity: rule.severity || 'minor', category: 'performance', ...issue });
      }
      continue;
    }
    for (let i = 0; i < lines.length; i++) {
      const hasMatch = rule.patterns.some(p => p.test(lines[i]));
      const hasAnti = rule.antiPatterns ? rule.antiPatterns.some(p => p.test(lines[i])) : false;
      if (hasMatch && !hasAnti) {
        issues.push({
          rule: ruleName,
          severity: 'major',
          category: 'performance',
          lineStart: i + 1,
          lineEnd: i + 1,
          message: rule.message,
          suggestion: rule.suggestion,
        });
      }
    }
  }
  return issues;
}

function checkTestCoverage(code, filename) {
  const hasTest = /(?:describe|it|test|spec|assert|expect)\s*\(/.test(code);
  const isTestFile = /(?:\.test\.|\.spec\.|_test\.|test_)/.test(filename || '') || /(?:describe|it|test)\s*\(/.test(code);
  let coverageEstimate = 'unknown';
  const testPatterns = code.match(/(?:it|test)\s*\(\s*['"]/g) || [];
  const codePatterns = code.match(/(?:function|const|let|var|class)\s+\w+/g) || [];
  if (testPatterns.length > 0 && codePatterns.length > 0) {
    const ratio = testPatterns.length / codePatterns.length;
    if (ratio > 0.8) coverageEstimate = 'high';
    else if (ratio > 0.5) coverageEstimate = 'medium';
    else if (ratio > 0.2) coverageEstimate = 'low';
    else coverageEstimate = 'very-low';
  }
  return {
    hasTestFiles: hasTest,
    isTestFile,
    testCount: testPatterns.length,
    codePatternCount: codePatterns.length,
    coverageEstimate,
  };
}

function analyzeDocumentation(code, filename) {
  const issues = [];
  const lines = code.split('\n');
  for (const [ruleName, rule] of Object.entries(DOCUMENTATION_PATTERNS)) {
    if (rule.check) {
      const found = rule.check(lines);
      for (const issue of found) {
        issues.push({ rule: ruleName, severity: rule.severity || 'minor', category: 'documentation', ...issue });
      }
    }
  }
  const totalFunctions = (code.match(/(?:function|const|let|var)\s+\w+/g) || []).length;
  const documentedFunctions = (code.match(/\/\*\*/g) || []).length;
  const docRatio = totalFunctions > 0 ? documentedFunctions / totalFunctions : 1;
  return {
    issues,
    metrics: {
      totalFunctions,
      documentedFunctions,
      documentationRatio: Math.round(docRatio * 100),
    },
  };
}

function suggestRefactoring(code) {
  const lines = code.split('\n');
  const suggestions = [];
  for (const [ruleName, rule] of Object.entries(REFACTORING_PATTERNS)) {
    if (rule.check) {
      const found = rule.check(lines);
      for (const issue of found) {
        suggestions.push({ rule: ruleName, severity: 'minor', category: 'refactoring', ...issue });
      }
    }
  }
  return suggestions;
}

function calculateScore(issues) {
  const weights = { critical: 25, major: 10, minor: 3, nitpick: 1 };
  let deduction = 0;
  for (const issue of issues) {
    deduction += weights[issue.severity] || 1;
  }
  return Math.max(0, Math.min(100, 100 - deduction));
}

function generateRecommendations(allIssues, complexity, testCoverage, documentation) {
  const recommendations = [];
  const criticalIssues = allIssues.filter(i => i.severity === 'critical');
  if (criticalIssues.length > 0) {
    recommendations.push({
      priority: 'high',
      category: 'security',
      message: `${criticalIssues.length} critical issue(s) require immediate attention`,
      issues: criticalIssues.map(i => i.message),
    });
  }
  if (complexity.cyclomatic > 10) {
    recommendations.push({
      priority: 'high',
      category: 'complexity',
      message: 'High cyclomatic complexity detected',
      suggestion: 'Break down complex functions into smaller, focused methods',
    });
  }
  if (testCoverage.coverageEstimate === 'low' || testCoverage.coverageEstimate === 'very-low') {
    recommendations.push({
      priority: 'medium',
      category: 'testing',
      message: `Test coverage is ${testCoverage.coverageEstimate} (${testCoverage.testCount} tests)`,
      suggestion: 'Add unit tests for uncovered code paths',
    });
  }
  if (documentation.metrics.documentationRatio < 50) {
    recommendations.push({
      priority: 'low',
      category: 'documentation',
      message: `Only ${documentation.metrics.documentationRatio}% of functions are documented`,
      suggestion: 'Add JSDoc comments to public functions and exported APIs',
    });
  }
  return recommendations;
}

const SYSTEM_PROMPT = `You are an expert senior software engineer conducting a thorough code review.

Analyze the code diff for:
1. **Correctness** - logic bugs, edge cases, null safety, race conditions
2. **Security** - injection risks, auth issues, data exposure, unsafe deserialization
3. **Performance** - N+1 queries, memory leaks, unnecessary allocations, async bottlenecks
4. **Maintainability** - code complexity, duplication, naming, modularity
5. **Style & Standards** - consistency with language idioms, formatting

Return a JSON object with EXACTLY these fields:
{
  "overallScore": <integer 0-100>,
  "verdict": "Approved" | "Changes Requested" | "Blocked",
  "issues": [
    {
      "severity": "critical" | "major" | "minor" | "nitpick",
      "category": "correctness" | "security" | "performance" | "maintainability" | "style",
      "lineStart": <integer or null>,
      "lineEnd": <integer or null>,
      "message": "<clear description of the issue>",
      "suggestion": "<specific code suggestion for fix>"
    }
  ],
  "positives": ["<what was done well>", ...],
  "summary": "<concise overall review summary>",
  "estimatedEffort": "low" | "medium" | "high"
}

Severity guide:
- critical: will cause bugs or security vulnerabilities in production
- major: significant quality concern, should be addressed before merge
- minor: could be improved, not blocking
- nitpick: personal preference, optional`;

function buildContext(args) {
  const lines = [`Review Style: ${args.reviewStyle || "balanced"}`];
  if (args.filename) lines.push(`File: ${args.filename}`);
  if (args.language) lines.push(`Language: ${args.language}`);
  if (args.focusAreas?.length) lines.push(`Focus Areas: ${args.focusAreas.join(", ")}`);
  lines.push("---");
  lines.push("CODE DIFF:");
  lines.push(args.diff);
  return lines.join("\n");
}

function mergeAnalysisResults(staticAnalysis, llmResult) {
  const allIssues = [...staticAnalysis.issues];
  if (llmResult?.issues) {
    for (const issue of llmResult.issues) {
      const isDuplicate = allIssues.some(
        existing => existing.lineStart === issue.lineStart && existing.message === issue.message
      );
      if (!isDuplicate) allIssues.push(issue);
    }
  }
  allIssues.sort((a, b) => {
    const sevOrder = { critical: 0, major: 1, minor: 2, nitpick: 3 };
    return (sevOrder[a.severity] ?? 4) - (sevOrder[b.severity] ?? 4);
  });
  return allIssues;
}

export function analyzeCodeStatic(code, filename) {
  const language = detectLanguage(filename, code);
  const complexity = calculateComplexity(code);
  const securityIssues = runSecurityScan(code);
  const codeSmells = detectCodeSmells(code);
  const bestPractices = checkBestPractices(code);
  const performanceIssues = analyzePerformance(code);
  const testCoverage = checkTestCoverage(code, filename);
  const documentation = analyzeDocumentation(code, filename);
  const refactoringSuggestions = suggestRefactoring(code);

  const allStaticIssues = [
    ...securityIssues.map(i => ({ ...i, category: 'security' })),
    ...codeSmells,
    ...bestPractices.map(i => ({ ...i, category: i.category || 'style' })),
    ...performanceIssues,
    ...documentation.issues.map(i => ({ ...i, category: 'documentation' })),
  ];

  const score = calculateScore(allStaticIssues);
  const recommendations = generateRecommendations(allStaticIssues, complexity, testCoverage, documentation);

  return {
    language,
    complexity,
    security: { issues: securityIssues, count: securityIssues.length, hasCritical: securityIssues.some(i => i.severity === 'critical') },
    codeSmells: { issues: codeSmells, count: codeSmells.length },
    bestPractices: { issues: bestPractices, count: bestPractices.length },
    performance: { issues: performanceIssues, count: performanceIssues.length },
    testCoverage,
    documentation,
    refactoring: { suggestions: refactoringSuggestions, count: refactoringSuggestions.length },
    score,
    recommendations,
    issues: allStaticIssues,
    analyzedAt: new Date().toISOString(),
  };
}

export async function reviewCode(args) {
  const client = getLLMClient();
  const modelName = getModel();

  const context = buildContext(args);

  const staticAnalysis = args.skipStaticAnalysis
    ? null
    : analyzeCodeStatic(args.diff, args.filename);

  const response = await client.chat.completions.create({
    model: modelName,
    messages: [
      { role: "system", content: SYSTEM_PROMPT },
      { role: "user", content: `Review this code diff:\n\n${context}` }
    ],
    response_format: { type: "json_object" },
    temperature: 0.1,
    max_tokens: 3000
  });

  const content = response.choices[0]?.message?.content;
  if (!content) throw new Error("LLM returned empty response");

  const llmResult = JSON.parse(content);

  const mergedIssues = staticAnalysis
    ? mergeAnalysisResults(staticAnalysis, llmResult)
    : (llmResult.issues || []).map(issue => ({
        severity: issue.severity,
        category: issue.category,
        lineStart: issue.lineStart ?? null,
        lineEnd: issue.lineEnd ?? null,
        message: issue.message,
        suggestion: issue.suggestion || ""
      }));

  const finalScore = staticAnalysis
    ? Math.round((staticAnalysis.score + (llmResult.overallScore || 70)) / 2)
    : (llmResult.overallScore || 70);

  return {
    overallScore: finalScore,
    verdict: llmResult.verdict || (finalScore >= 80 ? "Approved" : finalScore >= 50 ? "Changes Requested" : "Blocked"),
    issues: mergedIssues,
    positives: llmResult.positives || [],
    summary: llmResult.summary || "",
    estimatedEffort: llmResult.estimatedEffort || "medium",
    staticAnalysis: staticAnalysis || null,
    filename: args.filename || "",
    reviewedAt: new Date().toISOString()
  };
}

export async function batchReviewCode(args) {
  const results = [];
  for (const file of args.files) {
    const result = await reviewCode({
      diff: file.diff,
      filename: file.filename,
      language: file.language,
      reviewStyle: args.reviewStyle,
      focusAreas: args.focusAreas
    });
    results.push(result);
  }
  return {
    batchId: args.batchId || `batch_${Date.now()}`,
    totalFiles: results.length,
    approved: results.filter(r => r.verdict === "Approved").length,
    changesRequested: results.filter(r => r.verdict === "Changes Requested").length,
    blocked: results.filter(r => r.verdict === "Blocked").length,
    totalIssues: results.reduce((sum, r) => sum + r.issues.length, 0),
    avgScore: Math.round(results.reduce((sum, r) => sum + r.overallScore, 0) / results.length),
    results
  };
}

export async function reviewPR(args) {
  const token = process.env.GITHUB_TOKEN;
  if (!token) throw new Error("GITHUB_TOKEN environment variable is required for PR review");

  const url = `https://api.github.com/repos/${args.repoOwner}/${args.repoName}/pulls/${args.prNumber}`;
  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: "application/vnd.github.v3.diff",
    "User-Agent": "code-review-agent"
  };

  const diffResponse = await fetch(url, { headers });
  if (!diffResponse.ok) {
    throw new Error(`GitHub API error: ${diffResponse.status} ${diffResponse.statusText}`);
  }

  const diff = await diffResponse.text();

  return await reviewCode({
    diff,
    reviewStyle: args.reviewStyle,
    focusAreas: args.focusAreas,
    filename: `${args.repoOwner}/${args.repoName}#${args.prNumber}`
  });
}

export default {
  reviewCode,
  batchReviewCode,
  reviewPR,
  analyzeCodeStatic,
  detectLanguage,
  calculateComplexity,
  runSecurityScan,
  detectCodeSmells,
  checkBestPractices,
  analyzePerformance,
  checkTestCoverage,
  analyzeDocumentation,
  suggestRefactoring,
};
