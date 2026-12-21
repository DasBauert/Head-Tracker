import { useState } from 'react'

import { CameraView } from './CameraView'

/**
 * Fixed image (e.g. a dataset example) with an SVG overlay in image pixels - like
 * CameraView, the image size is taken from the loaded image.
 */
export function StillImage({
  src,
  label,
  children
}: {
  src: string
  label?: string
  children?: React.ReactNode
}): React.JSX.Element {
  const [size, setSize] = useState<{ src: string; w: number; h: number } | null>(null)
  const known = size?.src === src ? size : null
  return (
    <>
      <img
        src={src}
        alt=""
        className="hidden"
        onLoad={(e) => {
          // read the values immediately - currentTarget is already null in the state updater
          const w = e.currentTarget.naturalWidth
          const h = e.currentTarget.naturalHeight
          setSize({ src, w, h })
        }}
      />
      <CameraView
        role="still"
        width={known?.w ?? 640}
        height={known?.h ?? 480}
        sessionKey={src}
        src={src}
        label={label}
      >
        {known && children}
      </CameraView>
    </>
  )
}
