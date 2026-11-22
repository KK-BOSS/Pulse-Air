export default function ErrorBanner({ message, onRetry }) {
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700 sm:flex-row sm:items-center sm:justify-between">
      <span>{message}</span>
      {onRetry && (
        <button
          onClick={onRetry}
          className="self-start rounded-lg bg-red-600 px-3 py-1.5 font-medium text-white hover:bg-red-700 sm:self-auto"
        >
          Retry
        </button>
      )}
    </div>
  )
}