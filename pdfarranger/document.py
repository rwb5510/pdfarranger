# Copyright (C) 2026 pdfarranger contributors
#
# pdfarranger is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this program; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.

import gettext

from .pdfarranger import (
    PageOperations, Gtk, Gdk, GObject, GLib, Gio, Pango, undo, exporter,
    CellRendererImage, IconviewCursor, IconviewDragSelect, IconviewPanView,
    Dims, Sides, _img_to_pdf, malloc_trim, get_file_path_from_uri,
    EncryptionPasswordDialog, is_same_page_size, sorted_selection_indices,
    is_selection_contiguous, encode_page_drag, decode_page_drag, page_drag_action_is_move,
    MODEL_ROW_INTERN, MODEL_ROW_EXTERN, TEXT_URI_LIST, MODEL_ROW_SAME_APP,
    TARGETS_IV, TARGETS_SW,
)
from .session import document_occupied

_ = gettext.gettext


def save_documents_then(documents, on_complete):
    """Save an approved close plan serially without blocking GTK's event loop.

    A failed save or a cancelled Save As leaves every document open. Return
    whether the entire plan completed synchronously; asynchronous completion
    invokes on_complete from the last successful export callback.
    """
    pending = iter(documents)
    completed = False

    def advance(success=True):
        nonlocal completed
        if not success:
            return
        doc = next(pending, None)
        if doc is None:
            on_complete()
            completed = True
            return
        doc._save_callback = advance
        try:
            doc.save_or_choose()
        except Exception:
            doc._save_callback = None
            raise
        if not doc.is_busy() and doc._save_callback is advance:
            # Save As was cancelled, the gate was unavailable, or save() was
            # synchronous. No export callback will arrive for this attempt.
            doc._save_callback = None
            advance(not doc.is_unsaved)

    advance()
    return completed


class Document(PageOperations):
    def __init__(self, app, doc_id: int):
        self.app = app
        self.id = doc_id
        self.host = app if app is not None else None
        self.gtk_window = getattr(app, 'window', None) if app is not None else None
        self.model = None
        self.undomanager = None
        self.iconview = None
        self.sw = None
        self.sw_width = 0
        self.cellthmb = None
        self.pdfqueue = []
        self.metadata = {}
        self.save_file = None
        self.export_file = None
        self.is_unsaved = False
        self.password = None
        self.zoom_level = None
        self.zoom_level_old = 0
        self.zoom_level_limits = [-10, 80]
        self.zoom_scale = None
        self.zoom_fit = False
        self.fit_one_page = True
        self.find_text = ""
        self.rendering_thread = None
        self.export_process = None
        self.post_action = None
        self._save_callback = None
        self.render_id = None
        self.nfile = 0
        self.layer_pos = (0.5, 0.5)
        self.drag_path = None
        self.drag_pos = Gtk.IconViewDropPosition.DROP_RIGHT if Gtk else None
        self.pressed_button = None
        self.click_path = None
        self.scroll_path = None
        self.vadj_percent = None
        self.target_is_intern = True
        self.id_scroll_to_sel = None
        self.iv_auto_scroll_timer = None
        self.set_iv_visible_id = None
        self.end_rubberbanding = False
        self.visible_range = None
        self.iv_cursor = None
        self.iv_drag_select = None
        self.iv_pan_view = None

    def occupied(self) -> bool:
        return document_occupied(len(self.pdfqueue), len(self.metadata))

    def release_renderer(self) -> None:
        thread = self.rendering_thread
        if thread is not None:
            thread.quit = True

    def is_busy(self) -> bool:
        return bool(self.app and hasattr(self.app, 'save_gate') and self.app.save_gate.busy_id == self.id)

    def begin_export(self) -> bool:
        if not self.app or not hasattr(self.app, 'save_gate'):
            return True
        if self.app.save_gate.busy_id == self.id:
            return True
        if not self.app.save_gate.can_start():
            return False
        self.app.save_gate.start(self.id)
        if hasattr(self.app, 'windows'):
            for win in self.app.windows:
                if hasattr(win, 'show_model'):
                    win.show_model()
        return True

    def finish_export(self):
        if self.app and hasattr(self.app, 'save_gate') and self.app.save_gate.busy_id == self.id:
            self.app.save_gate.finish()
            if hasattr(self.app, 'windows'):
                for win in self.app.windows:
                    if hasattr(win, 'show_model'):
                        win.show_model()

    def destroy(self):
        self.release_renderer()
        if self.rendering_thread:
            self.rendering_thread.join(timeout=0.15)
            self.rendering_thread.pdfqueue = []
        if self.export_process:
            self.export_process.join(timeout=0.15)
            if self.export_process.is_alive():
                self.export_process.terminate()
                self.export_process.join()
        if self.sw and hasattr(self.sw, 'get_parent') and self.sw.get_parent():
            self.sw.get_parent().remove(self.sw)
        if self.iconview:
            self.iconview.unselect_all()
            if self.iconview.get_model():
                self.iconview.get_model().clear()
        self.pdfqueue.clear()
        malloc_trim()

    @property
    def config(self):
        """Application preferences used by shared document operations."""
        return self.app.config

    @property
    def tmp_dir(self):
        return self.app.tmp_dir

    @property
    def import_directory(self):
        return self.app.import_directory

    def set_import_directory(self, value):
        self.app.import_directory = value

    @import_directory.setter
    def import_directory(self, value):
        self.set_import_directory(value)

    @property
    def export_directory(self):
        return self.app.export_directory

    @export_directory.setter
    def export_directory(self, value):
        self.app.export_directory = value

    @property
    def window(self):
        """Dialog parent. PageAdder and PDFDoc already read app.window."""
        return self.gtk_window

    def retitle(self):
        """Forward title update to host window if present."""
        if hasattr(self, 'host') and self.host:
            self.host.retitle()

    def build_view(self, sw_parent_unused=None):
        if Gtk is None:
            return
        # Create a scrolled window to hold the thumbnails-container
        self.sw = Gtk.ScrolledWindow()
        self.sw.drag_dest_set(Gtk.DestDefaults.HIGHLIGHT |
                              Gtk.DestDefaults.DROP,
                              TARGETS_SW,
                              Gdk.DragAction.COPY)
        self.sw.connect('drag_data_received', self.sw_dnd_received_data)
        self.sw.connect('button_press_event', self.sw_button_press_event)
        self.sw.connect('scroll_event', self.sw_scroll_event)

        # Create ListStore model and IconView
        self.model = Gtk.ListStore(GObject.TYPE_PYOBJECT, str)
        self.undomanager = undo.Manager(self)
        if self.app and hasattr(self.app, 'config'):
            self.zoom_set(self.app.config.zoom_level())

        self.iconview = Gtk.IconView(self.model)
        self.iconview.clear()
        self.iconview.set_item_width(-1)

        self.cellthmb = CellRendererImage()
        self.cellthmb.set_padding(3, 3)
        self.cellthmb.set_alignment(0.5, 0.5)
        self.iconview.pack_start(self.cellthmb, False)
        self.iconview.set_cell_data_func(self.cellthmb, self.set_cellrenderer_data, None)
        self.iconview.set_text_column(1)
        cell_text_renderer = self.iconview.get_cells()[1]
        cell_text_renderer.props.ellipsize = Pango.EllipsizeMode.MIDDLE

        self.iconview.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        self.iconview.enable_model_drag_source(Gdk.ModifierType.BUTTON1_MASK,
                                               TARGETS_IV,
                                               Gdk.DragAction.COPY |
                                               Gdk.DragAction.MOVE)
        self.iconview.enable_model_drag_dest(TARGETS_IV,
                                             Gdk.DragAction.COPY |
                                             Gdk.DragAction.MOVE)
        self.iconview.connect('drag_begin', self.iv_drag_begin)
        self.iconview.connect('drag_data_get', self.iv_dnd_get_data)
        self.iconview.connect('drag_data_received', self.iv_dnd_received_data)
        self.iconview.connect('drag_data_delete', self.iv_dnd_data_delete)
        self.iconview.connect('drag_motion', self.iv_dnd_motion)
        self.iconview.connect('drag_leave', self.iv_dnd_leave_end)
        self.iconview.connect('drag_end', self.iv_dnd_leave_end)
        self.iconview.connect('button_press_event', self.iv_button_press_event)
        self.iconview.connect('motion_notify_event', self.iv_motion)
        self.iconview.connect('button_release_event', self.iv_button_release_event)
        self.iconview.connect('style_updated', self.set_text_renderer_cell_height)
        self.iconview.connect('key_press_event', self.iv_key_press_event)
        self.iconview.connect('size_allocate', self.iv_size_allocate)

        self.sw.add(self.iconview)
        self.sw_width = 0
        self.sw.connect('size_allocate', self.sw_size_allocate)

        vscrollbar = self.sw.get_vscrollbar()
        vscrollbar.connect('value_changed', self.vscrollbar_value_changed)
        vscrollbar.props.adjustment.step_increment = 75

        self.iv_cursor = IconviewCursor(self)
        self.iv_drag_select = IconviewDragSelect(self)
        self.iv_pan_view = IconviewPanView(self)
