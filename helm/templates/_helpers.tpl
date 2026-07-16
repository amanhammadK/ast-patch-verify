{{- define "code-review-agent.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "code-review-agent.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- code-review-agent := default .Chart.Name .Values.nameOverride }}
{{- if contains code-review-agent .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name code-review-agent | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{- define "code-review-agent.labels" -}}
helm.sh/chart: {{ include "code-review-agent.name" . }}-{{ .Chart.Version | replace "+" "_" }}
{{ include "code-review-agent.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "code-review-agent.selectorLabels" -}}
app.kubernetes.io/name: {{ include "code-review-agent.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}
{{- define "code-review-agent.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "code-review-agent.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}
