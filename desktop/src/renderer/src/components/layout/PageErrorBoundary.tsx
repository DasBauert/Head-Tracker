import { Component, type ErrorInfo, type ReactNode } from 'react'
import { AlertTriangle, RotateCcw } from 'lucide-react'

import { Button } from '@renderer/components/ui/button'
import i18n from '@renderer/i18n'

interface State {
  error: Error | null
}

/**
 * Catches rendering errors of a page: instead of an empty app a message
 * appears, sidebar/header stay usable. When the page changes (resetKey), it
 * tries again.
 */
export class PageErrorBoundary extends Component<{ resetKey: string; children: ReactNode }, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error('Page crashed:', error, info.componentStack)
  }

  componentDidUpdate(prev: { resetKey: string }): void {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null })
  }

  render(): ReactNode {
    const { error } = this.state
    if (!error) return this.props.children
    return (
      <div className="mx-auto flex max-w-3xl flex-col gap-3 p-6">
        <div className="flex items-start gap-3 rounded-lg border border-destructive/40 bg-destructive/10 p-4">
          <AlertTriangle className="mt-0.5 size-5 shrink-0 text-destructive" />
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium">{i18n.t('errors.pageCrashed')}</p>
            <pre className="selectable mt-2 overflow-auto font-mono text-xs whitespace-pre-wrap text-muted-foreground">
              {error.message}
            </pre>
          </div>
          <Button size="sm" variant="outline" onClick={() => this.setState({ error: null })}>
            <RotateCcw />
            {i18n.t('errors.retry')}
          </Button>
        </div>
      </div>
    )
  }
}
