import { messages } from '@/messages'
import { Button } from '@/shared/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/shared/ui/dialog'
import { useEditorStore } from '../editor-store'
import { SHORTCUT_ROWS } from './shortcuts'

/** The keyboard map of the editor: opened from the toolbar, from `?`, and closed with Esc like any dialog. */
export function ShortcutsDialog() {
  const open = useEditorStore((state) => state.shortcutsOpen)
  const setOpen = useEditorStore((state) => state.setShortcutsOpen)

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent data-testid="shortcuts-dialog" className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{messages.shortcuts.title}</DialogTitle>
          <DialogDescription>{messages.shortcuts.description}</DialogDescription>
        </DialogHeader>
        <table className="w-full text-left text-[13px]">
          <thead className="text-muted-foreground text-xs">
            <tr>
              <th scope="col" className="w-1/2 pb-1.5 font-medium">
                {messages.shortcuts.keyColumn}
              </th>
              <th scope="col" className="pb-1.5 font-medium">
                {messages.shortcuts.actionColumn}
              </th>
            </tr>
          </thead>
          <tbody>
            {SHORTCUT_ROWS.map((row) => (
              <tr key={row} className="border-t">
                <th scope="row" className="py-1.5 pr-3 font-medium">
                  {messages.shortcuts.keys[row]}
                </th>
                <td className="text-muted-foreground py-1.5">{messages.shortcuts.actions[row]}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <DialogFooter>
          <Button variant="outline" size="sm" onClick={() => setOpen(false)}>
            {messages.shortcuts.close}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
