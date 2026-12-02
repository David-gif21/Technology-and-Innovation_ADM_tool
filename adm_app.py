"""ADM first image-review prototype. Launch with Start ADM.cmd."""
from pathlib import Path
import json
import os
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageOps
from measurement import calibrate, reference_geometry, candidate_from_pixels, detect_red, build_export
from dynamo_export import graph_text

ROOT = Path(__file__).resolve().parent
INK = '#152327'
BLUE = '#405FA7'
PALE = '#E5F3FB'
PEACH = '#FFD9C5'


class ADMApp:
    def __init__(self, root):
        self.root = root
        root.title('ADM')
        menu = tk.Menu(root)
        file_menu = tk.Menu(menu, tearoff=False)
        file_menu.add_command(label='Convert saved JSON to Dynamo...', command=self.convert_json)
        menu.add_cascade(label='File', menu=file_menu)
        root.configure(menu=menu)
        width = min(1180, root.winfo_screenwidth() - 60)
        height = min(800, root.winfo_screenheight() - 140)
        root.geometry(f'{width}x{height}+30+25')
        root.minsize(min(900, width), min(560, height))
        root.configure(bg='white')
        self.image = None
        self.path = None
        self.calibration = []
        self.original = []
        self.candidates = []
        self.selected = None
        self.mode = None
        self.pending = []
        self.scale = None
        self.photo = None
        self.view_scale = 1
        self.origin = (0, 0)
        self.started = False
        self.known = tk.StringVar(value='4000')
        self.note = tk.StringVar(value='Step 1: Upload your plan to begin.')
        self.result = tk.StringVar(value='— mm')
        self.scale_text = tk.StringVar(value='Scale not set')
        self.detail = tk.StringVar(value='Choose the original centreline, then detect the red mark.')
        self.status = tk.StringVar(value='Image review prototype · Revit handover is a separate step')
        self.build_ui()
        self.known.trace_add('write', self.dimension_changed)
        self.started = True

    def label(self, parent, text='', size=12, bold=False, **kwargs):
        return tk.Label(parent, text=text, font=('Segoe UI', size, 'bold' if bold else 'normal'),
                        fg=INK, bg=parent.cget('bg'), **kwargs)

    def button(self, parent, label, command, colour=PALE):
        return tk.Button(parent, text=label, command=command, bg=colour, fg=INK,
                         activebackground='#C9DDF1', font=('Segoe UI', 11, 'bold'),
                         relief='flat', bd=0, padx=12, pady=8, cursor='hand2')

    def build_ui(self):
        # Reserve the action bar before packing the expanding workspace.
        # Export must not compete with the review panel's variable-height text.
        bottom = tk.Frame(self.root, bg='white')
        bottom.pack(side='bottom', fill='x', padx=24, pady=(8, 14))
        self.export_button = self.button(bottom, '5  Confirm & export', self.export, '#EAF4DF')
        self.export_button.pack(side='right', padx=(16, 0))
        self.export_button.configure(state='disabled')
        footer_text = tk.Frame(bottom, bg='white')
        footer_text.pack(side='left', fill='both', expand=True)
        self.label(footer_text, 'Export a Dynamo file after reviewing the detected move.', 10).pack(anchor='w')
        status_label = self.label(footer_text, size=10, textvariable=self.status, anchor='w')
        status_label.pack(fill='x')
        footer_text.bind('<Configure>', lambda event: status_label.configure(wraplength=max(100, event.width)))
        header = tk.Frame(self.root, bg='white')
        header.pack(fill='x', padx=24, pady=(16, 10))
        self.label(header, 'ADM', 23, True).pack(anchor='w')
        self.label(header, 'Measure one parallel wall move from a red mark on a plan.', 12).pack(anchor='w', pady=(3, 0))
        tools = tk.Frame(self.root, bg='white')
        tools.pack(fill='x', padx=24, pady=(0, 10))
        self.button(tools, '1  Upload plan', self.upload).pack(side='left', padx=(0, 8))
        self.button(tools, '2  Set scale', lambda: self.begin('scale'), PEACH).pack(side='left', padx=(0, 8))
        self.button(tools, '3  Mark original', lambda: self.begin('original'), PEACH).pack(side='left', padx=(0, 8))
        self.button(tools, '4  Detect red line', self.detect).pack(side='left', padx=(0, 8))
        self.button(tools, 'Reset marks', self.reset).pack(side='left')
        self.instruction = tk.Label(self.root, textvariable=self.note, bg='#EFF5FA', fg=BLUE,
                                    font=('Segoe UI', 11, 'bold'), anchor='w', padx=14, pady=10)
        self.instruction.pack(fill='x', padx=24)
        main = tk.Frame(self.root, bg='white')
        main.pack(fill='both', expand=True, padx=24, pady=12)
        # Allocate the review panel first so a large image cannot squeeze it out.
        right = tk.Frame(main, bg=PALE, width=310)
        right.pack(side='right', fill='y', padx=(16, 0))
        right.pack_propagate(False)
        review_canvas = tk.Canvas(right, bg=PALE, highlightthickness=0, width=290)
        review_scroll = ttk.Scrollbar(right, orient='vertical', command=review_canvas.yview)
        review_scroll.pack(side='right', fill='y')
        review_canvas.pack(side='left', fill='both', expand=True)
        review_canvas.configure(yscrollcommand=review_scroll.set)
        review_content = tk.Frame(review_canvas, bg=PALE)
        review_window = review_canvas.create_window((0, 0), window=review_content, anchor='nw')
        review_content.bind('<Configure>', lambda event: review_canvas.configure(scrollregion=review_canvas.bbox('all')))
        review_canvas.bind('<Configure>', lambda event: review_canvas.itemconfigure(review_window, width=event.width))
        left = tk.Frame(main, bg='white')
        left.pack(side='left', fill='both', expand=True)
        self.canvas = tk.Canvas(left, bg='#F3F5F5', highlightthickness=1, highlightbackground='#CDDADF')
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda event: self.draw())
        self.canvas.bind('<Button-1>', self.click)
        self.canvas.bind('<Motion>', self.pointer)
        self.label(left, 'Red = your mark     Grey = original reference     Blue dashed = interpreted target', 10).pack(anchor='w', pady=7)
        inner = tk.Frame(review_content, bg=PALE)
        inner.pack(fill='both', expand=True, padx=17, pady=10)
        self.label(inner, 'Review the move', 16, True).pack(anchor='w')
        self.label(inner, 'Known dimension (mm)', 10).pack(anchor='w', pady=(8, 3))
        ttk.Entry(inner, textvariable=self.known, font=('Segoe UI', 13)).pack(fill='x')
        self.label(inner, size=10, textvariable=self.scale_text).pack(anchor='w', pady=(5, 6))
        self.label(inner, 'Perpendicular movement', 11).pack(anchor='w')
        tk.Label(inner, textvariable=self.result, font=('Segoe UI', 24, 'bold'), bg=PALE, fg=BLUE).pack(anchor='w', pady=(2, 4))
        self.label(inner, 'Detected candidates', 11, True).pack(anchor='w', pady=(5, 4))
        self.listbox = tk.Listbox(inner, height=2, font=('Segoe UI', 10), relief='flat', exportselection=False)
        self.listbox.pack(fill='x')
        self.listbox.bind('<<ListboxSelect>>', self.choose_candidate)
        self.label(inner, size=10, textvariable=self.detail, wraplength=255, justify='left').pack(anchor='w', pady=6)
        self.button(inner, 'Correct line manually', lambda: self.begin('target'), PEACH).pack(fill='x', pady=4)
        self.label(inner, 'Exports a Dynamo file with your distance.\nConfirm the direction in Revit.', 10, wraplength=255, justify='left').pack(anchor='w', pady=8)
        self.root.bind('<Escape>', lambda event: self.cancel_points())

    def clear_measurement(self):
        self.candidates = []
        self.selected = None
        self.listbox.delete(0, 'end')
        self.result.set('— mm')
        self.export_button.configure(state='disabled')
        self.detail.set('Detect the red mark after setting the scale and original line.')

    def reset(self):
        self.calibration = []
        self.original = []
        self.scale = None
        self.mode = None
        self.pending = []
        self.scale_text.set('Scale not set')
        self.clear_measurement()
        self.note.set('Click Set scale, then the two ends of the known dimension. Esc cancels point selection.' if self.image is not None else 'Step 1: Upload your plan to begin.')
        self.draw()

    def load_image(self, path):
        try:
            with Image.open(path) as source:
                image = ImageOps.exif_transpose(source).convert('RGB')
                if image.width * image.height > 30_000_000:
                    raise ValueError('Use an image smaller than 30 megapixels for this first version.')
                self.image = image.copy()
            self.path = Path(path)
            self.reset()
            self.status.set('Loaded ' + self.path.name + ' · ' + str(self.image.width) + ' × ' + str(self.image.height) + ' pixels')
            self.draw()
        except Exception as error:
            messagebox.showerror('Image could not be opened', str(error), parent=self.root)

    def upload(self):
        path = filedialog.askopenfilename(parent=self.root, title='Choose a plan scan', filetypes=[('Plan images', '*.png *.jpg *.jpeg *.bmp *.tif *.tiff')])
        if path:
            self.load_image(path)

    def dimension_changed(self, *_):
        if not self.started:
            return
        self.clear_measurement()
        self.scale = None
        try:
            if len(self.calibration) == 2:
                self.scale = calibrate(self.calibration, self.known.get())
        except ValueError:
            pass
        self.scale_text.set(f'{self.scale:.4f} mm / pixel' if self.scale else 'Scale needs a valid dimension')
        self.note.set('Dimension changed. Detect and review the line again before exporting.')
        self.draw()

    def begin(self, mode):
        if self.image is None:
            return
        if mode == 'target' and (not self.scale or len(self.original) != 2):
            messagebox.showinfo('Set the reference first', 'Set the scale and mark the original wall before correcting a target.', parent=self.root)
            return
        self.mode = mode
        self.pending = []
        self.clear_measurement()
        messages = {'scale':'Click the FIRST end of the known dimension.',
                    'original':'Click the FIRST point on the original wall CENTRELINE.',
                    'target':'Manual correction: click the FIRST point on the proposed centreline.'}
        self.note.set(messages[mode] + '  Esc cancels.')
        self.draw()

    def cancel_points(self):
        self.mode = None
        self.pending = []
        self.note.set('Point selection cancelled. Choose an action to continue.')
        self.draw()

    def image_point(self, x, y):
        ox, oy = self.origin
        return ((x-ox)/self.view_scale, (y-oy)/self.view_scale)

    def pointer(self, event):
        if self.image is not None and self.mode:
            x,y = self.image_point(event.x,event.y)
            self.status.set(f'Image position  {x:.1f}, {y:.1f} px · Selection uses original image pixels')

    def click(self, event):
        if self.image is None:
            self.upload()
            return
        if not self.mode:
            return
        x,y = self.image_point(event.x,event.y)
        if not (0 <= x < self.image.width and 0 <= y < self.image.height):
            return
        self.pending.append([float(x),float(y)])
        if len(self.pending) == 1:
            self.note.set('Now click the SECOND point. Choose points far apart. Esc cancels.')
            self.draw()
            return
        try:
            reference_geometry(self.pending)
            if self.mode == 'scale':
                self.scale = calibrate(self.pending, self.known.get())
                self.calibration = self.pending[:]
                self.scale_text.set(f'{self.scale:.4f} mm / pixel')
                self.note.set('Scale set. Click Mark original, then both ends of the original centreline.')
            elif self.mode == 'original':
                self.original = self.pending[:]
                self.note.set('Original centreline set. Click Detect red line.')
            else:
                self.candidates = [candidate_from_pixels(self.pending, self.original, 'manual target correction')]
                self.populate_candidates()
                self.note.set('Manual correction recorded. Review the blue overlay before exporting.')
        except ValueError as error:
            messagebox.showinfo('Try those points again', str(error), parent=self.root)
            self.pending = []
            self.draw()
            return
        self.mode = None
        self.pending = []
        self.draw()

    def detect(self):
        self.mode = None
        self.pending = []
        self.clear_measurement()
        if self.image is None or not self.scale or len(self.original) != 2:
            self.note.set('First set the scale and mark two points on the original wall centreline.')
            self.draw()
            return
        self.root.configure(cursor='watch')
        self.root.update_idletasks()
        try:
            self.candidates = detect_red(self.image, self.original)
            self.populate_candidates()
            if not self.candidates:
                self.note.set('No usable parallel red stroke found. Use a clearer mark or Correct line manually.')
            elif len(self.candidates) == 1:
                self.note.set('One red stroke found. Check the blue dashed interpretation, then Confirm & export.')
            else:
                self.note.set('Several red strokes found. Choose the intended line from Detected candidates.')
        except Exception as error:
            messagebox.showerror('Detection could not finish', str(error), parent=self.root)
        finally:
            self.root.configure(cursor='')
            self.draw()

    def populate_candidates(self):
        self.listbox.delete(0,'end')
        for i,item in enumerate(self.candidates):
            self.listbox.insert('end', f'Line {i+1}   {abs(item["offset_px"])*self.scale:.1f} mm')
        if len(self.candidates) == 1:
            self.listbox.selection_set(0)
            self.choose_candidate()

    def choose_candidate(self, event=None):
        indexes = self.listbox.curselection()
        if not indexes or not self.scale:
            return
        self.selected = self.candidates[indexes[0]]
        distance = abs(self.selected['offset_px'])*self.scale
        self.result.set(f'{distance:.1f} mm')
        mode = 'Manual correction' if self.selected['method'].startswith('manual') else 'Red stroke detected'
        self.detail.set(f'{mode}. The blue target is parallel to the original wall. Check its position against your mark.')
        self.export_button.configure(state='normal' if distance >= 0.1 else 'disabled')
        self.draw()

    def screen_point(self, point):
        return (self.origin[0]+point[0]*self.view_scale, self.origin[1]+point[1]*self.view_scale)

    def draw(self):
        if self.image is None:
            self.canvas.delete('all')
            width = max(1, self.canvas.winfo_width())
            height = max(1, self.canvas.winfo_height())
            cx, cy = width / 2, height / 2
            self.canvas.create_rectangle(28, 28, max(29, width-28), max(29, height-28), outline='#B9CADD', width=2, dash=(8, 5))
            self.canvas.create_text(cx, cy-40, text='Step 1: Upload your plan', fill=BLUE, font=('Segoe UI', 22, 'bold'), width=max(100, width-90), justify='center')
            self.canvas.create_text(cx, cy+18, text='Click here or use Upload plan above.\nChoose a plan with a known dimension and your red revision line.', fill=INK, font=('Segoe UI', 12), width=max(100, width-110), justify='center')
            self.canvas.configure(cursor='hand2')
            return
        self.canvas.configure(cursor='')
        width = max(1,self.canvas.winfo_width())
        height = max(1,self.canvas.winfo_height())
        self.view_scale = min((width-20)/self.image.width, (height-20)/self.image.height)
        if self.view_scale <= 0:
            return
        size = (max(1,round(self.image.width*self.view_scale)), max(1,round(self.image.height*self.view_scale)))
        self.origin = ((width-size[0])/2, (height-size[1])/2)
        self.photo = ImageTk.PhotoImage(self.image.resize(size, Image.Resampling.LANCZOS))
        self.canvas.delete('all')
        self.canvas.create_image(*self.origin, image=self.photo, anchor='nw')
        for points, colour, dash in [(self.calibration,'#54A749',None),(self.original,'#536772',None)]:
            if len(points) == 2:
                self.canvas.create_line(*self.screen_point(points[0]),*self.screen_point(points[1]),fill=colour,width=2,dash=dash)
                for point in points:
                    x,y=self.screen_point(point)
                    self.canvas.create_oval(x-5,y-5,x+5,y+5,fill=colour,outline='white')
        if self.selected:
            points=self.selected['target_points_px']
            self.canvas.create_line(*self.screen_point(points[0]),*self.screen_point(points[1]),fill=BLUE,width=3,dash=(9,5))
            midpoint=[sum(p[i] for p in points)/2 for i in range(2)]
            x,y=self.screen_point(midpoint)
            self.canvas.create_text(x+14,y,text=self.result.get(),anchor='w',fill=BLUE,font=('Segoe UI',14,'bold'))
        for point in self.pending:
            x,y=self.screen_point(point)
            self.canvas.create_oval(x-6,y-6,x+6,y+6,fill='#E9945D',outline='white',width=2)

    def export(self):
        if self.selected is None or not self.scale:
            return
        if not messagebox.askyesno('Approve this interpretation', f'Confirm the blue target line and export a {self.result.get()} movement?\n\nYou will confirm the direction separately in Dynamo.', parent=self.root):
            return
        try:
            record=build_export(self.path,self.image,self.calibration,self.known.get(),self.original,self.selected)
            self.save_movement(record)
        except Exception as error:
            messagebox.showerror('Export could not finish',str(error),parent=self.root)

    def convert_json(self):
        filename = filedialog.askopenfilename(parent=self.root, title='Choose your ADM movement JSON', filetypes=[('ADM measurement', '*.json')])
        if not filename:
            return
        try:
            record = json.loads(Path(filename).read_text(encoding='utf-8-sig'))
            graph_text(record)  # Validate before showing the save dialog.
            self.save_movement(record)
        except Exception as error:
            messagebox.showerror('Conversion could not finish', str(error), parent=self.root)

    def save_movement(self, record):
        exports = ROOT/'Exports'
        exports.mkdir(exist_ok=True)
        filename = filedialog.asksaveasfilename(parent=self.root, title='Save approved movement', initialdir=str(exports), initialfile='ADM movement '+record['revision_id'][:8]+'.dyn', defaultextension='.dyn', filetypes=[('Dynamo graph', '*.dyn'), ('ADM measurement', '*.json')])
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() not in ('.dyn', '.json'):
            raise ValueError('Save with a .dyn or .json extension.')
        is_graph = path.suffix.lower() == '.dyn'
        content = graph_text(record) if is_graph else json.dumps(record, indent=2)
        temp = path.with_suffix(path.suffix+'.tmp')
        temp.write_text(content, encoding='utf-8')
        os.replace(temp, path)
        self.status.set('Exported '+path.name)
        instructions = ('Open this .dyn file in Dynamo from Revit. Keep Manual mode. Run, select the wall, choose the direction and review the movement before confirming.' if is_graph else 'To convert this measurement later, use File > Convert saved JSON to Dynamo.')
        self.note.set('Saved. The exported file does not change Revit until you run and approve it there.')
        messagebox.showinfo('Movement saved', 'Saved to:\n'+str(path)+'\n\n'+instructions, parent=self.root)


if __name__ == '__main__':
    root=tk.Tk()
    app=ADMApp(root)
    root.mainloop()

