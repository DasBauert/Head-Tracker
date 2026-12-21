import {
  AlertTriangle,
  CheckCircle2,
  FolderOpen,
  Loader2,
  PackageOpen,
  Sparkles,
  XCircle
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { Button } from '@renderer/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@renderer/components/ui/card'
import { Input } from '@renderer/components/ui/input'
import { Label } from '@renderer/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue
} from '@renderer/components/ui/select'
import { Switch } from '@renderer/components/ui/switch'
import { Notice } from '@renderer/components/ui-extra/Notice'
import {
  useUnityExport,
  useUnityStatus,
  type ScreenLayout,
  type UnityStatus
} from '@renderer/lib/queries'
import type { Variant } from '@renderer/nav'

type Link = ScreenLayout['unity']

function StatusLine({
  ok,
  children
}: {
  ok: boolean | null
  children: React.ReactNode
}): React.JSX.Element {
  const Icon = ok === null ? AlertTriangle : ok ? CheckCircle2 : XCircle
  const color = ok === null ? 'text-warning' : ok ? 'text-success' : 'text-muted-foreground'
  return (
    <div className="flex items-center gap-2 text-xs">
      <Icon className={`size-3.5 shrink-0 ${color}`} />
      <span className="selectable min-w-0 break-words">{children}</span>
    </div>
  )
}

/**
 * Link to a Unity project: the app writes the head-tracking scripts and the
 * layout into Assets/HeadTracking and sets up the scene (batch mode when the
 * project is closed, otherwise the open editor does it on its next refresh).
 */
export function UnityCard({
  variant,
  link,
  autoUpdate,
  onAutoUpdate,
  onChange,
  canExport
}: {
  variant: Variant
  link: Link
  autoUpdate: boolean
  onAutoUpdate: (on: boolean) => void
  onChange: (link: Link) => void
  canExport: boolean
}): React.JSX.Element {
  const { t } = useTranslation()
  const status = useUnityStatus(variant).data
  const exportMutation = useUnityExport(variant)
  const build = status?.build
  const building = build?.state === 'running'

  const browse = async (): Promise<void> => {
    const path = await window.api.dialog.pickFolder(t('screens.unity.pickTitle'), link.project_path)
    if (path) onChange({ ...link, project_path: path })
  }

  const setUp = (): void => {
    exportMutation.mutate(
      { setup_scene: true },
      {
        onSuccess: (r) => {
          if (r.project_open) toast.info(t('screens.unity.switchToUnity'), { duration: 8000 })
          else toast.info(t('screens.unity.buildStarted'))
        },
        onError: (err) => toast.error(err.message)
      }
    )
  }

  return (
    <Card className="gap-0 py-0">
      <CardHeader className="border-b py-3 [.border-b]:pb-3">
        <CardTitle className="flex items-center gap-2 text-sm">
          <PackageOpen className="size-4" />
          {t('screens.unity.title')}
        </CardTitle>
      </CardHeader>
      <CardContent className="grid grid-cols-1 gap-4 py-4 lg:grid-cols-2">
        {/* left: which project and scene */}
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1">
            <Label className="text-[11px] font-normal text-muted-foreground">
              {t('screens.unity.project')}
            </Label>
            <div className="flex gap-2">
              <Input
                value={link.project_path}
                placeholder="D:\Unity\MyProject"
                className="h-8 flex-1 font-mono text-xs"
                onChange={(e) => onChange({ ...link, project_path: e.target.value })}
              />
              <Button size="sm" variant="outline" onClick={() => void browse()}>
                <FolderOpen />
                {t('screens.unity.browse')}
              </Button>
            </div>
          </div>
          <div className="grid grid-cols-1 gap-2">
            <div className="flex flex-col gap-1">
              <Label className="text-[11px] font-normal text-muted-foreground">
                {t('screens.unity.scene')}
              </Label>
              <Select
                value={link.scene_path || undefined}
                onValueChange={(v) => onChange({ ...link, scene_path: v })}
                disabled={!status?.scenes?.length}
              >
                <SelectTrigger size="sm" className="w-full text-xs">
                  <SelectValue placeholder={t('screens.unity.chooseScene')} />
                </SelectTrigger>
                <SelectContent>
                  {(status?.scenes ?? []).map((path) => (
                    <SelectItem key={path} value={path} className="text-xs">
                      {path.replace(/^Assets\//, '').replace(/\.unity$/, '')}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            {status?.project_ok && !status.editor && (
              <div className="flex flex-col gap-1">
                <Label className="text-[11px] font-normal text-muted-foreground">
                  {t('screens.unity.editorPath')}
                </Label>
                <Input
                  value={link.editor_path}
                  placeholder="...\Editor\Unity.exe"
                  className="h-8 font-mono text-xs"
                  onChange={(e) => onChange({ ...link, editor_path: e.target.value })}
                />
              </div>
            )}
          </div>

          <p className="text-[11px] text-muted-foreground">{t('screens.unity.hint')}</p>
        </div>

        {/* right: state of the project and setting it up */}
        <div className="flex flex-col gap-3">
          {status && <UnityStatusLines status={status} />}

          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              disabled={
                !status?.project_ok ||
                !status.scene_exists ||
                !canExport ||
                exportMutation.isPending ||
                building
              }
              onClick={setUp}
            >
              {building || exportMutation.isPending ? (
                <Loader2 className="animate-spin" />
              ) : (
                <Sparkles />
              )}
              {t('screens.unity.setup')}
            </Button>
          </div>
          <label className="flex items-center gap-2 text-xs">
            <Switch
              checked={autoUpdate}
              onCheckedChange={onAutoUpdate}
              disabled={!status?.exported}
            />
            {t('screens.unity.autoUpdate')}
          </label>

          {building && (
            <Notice tone="info" icon={Loader2}>
              {t('screens.unity.building')}
            </Notice>
          )}
          {build?.state === 'succeeded' && (
            <Notice tone="good" icon={CheckCircle2}>
              {t('screens.unity.built', { scene: link.scene_path })}
            </Notice>
          )}
          {build?.state === 'failed' && (
            <div className="flex flex-col gap-1">
              <Notice tone="bad" icon={XCircle}>
                {build.message ?? t('screens.unity.buildFailed')}
              </Notice>
              {(build.errors ?? []).map((e) => (
                <code key={e} className="selectable rounded bg-muted px-2 py-1 text-[11px]">
                  {e}
                </code>
              ))}
              {build.log_file && (
                <span className="selectable text-[11px] text-muted-foreground">
                  {t('screens.unity.log', { path: build.log_file })}
                </span>
              )}
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  )
}

function UnityStatusLines({ status }: { status: UnityStatus }): React.JSX.Element {
  const { t } = useTranslation()
  if (!status.project_ok)
    return status.error ? (
      <Notice tone="warn" icon={AlertTriangle}>
        {status.error}
      </Notice>
    ) : (
      <p className="text-xs text-muted-foreground">{t('screens.unity.noProject')}</p>
    )
  return (
    <div className="flex flex-col gap-1.5 rounded-md border bg-background/50 p-2.5">
      <StatusLine ok={Boolean(status.editor)}>
        {status.editor
          ? t('screens.unity.editorFound', { version: status.version })
          : t('screens.unity.editorMissing', { version: status.version ?? '?' })}
      </StatusLine>
      <StatusLine ok={status.project_open ? null : true}>
        {status.project_open ? t('screens.unity.open') : t('screens.unity.closed')}
      </StatusLine>
      <StatusLine ok={status.exported}>
        {status.exported ? t('screens.unity.isExported') : t('screens.unity.notExported')}
      </StatusLine>
      {!status.scene_exists && (
        <StatusLine ok={false}>
          {status.scenes?.length ? t('screens.unity.noSceneChosen') : t('screens.unity.noScenes')}
        </StatusLine>
      )}
    </div>
  )
}
