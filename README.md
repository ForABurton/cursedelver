# cursedelver

Terminal-based scientific data exploration & introspection environment for headless SSH and container-bound workflows. (very WIP)

Deep object-tree debugging, 3D & viewport ASCII visualization, notebook-style interaction, and specialized viewers for ML/AI, bioinformatics, geospatial, networks, volumes, tensors, dataframes, netlists, chemistry, and more.

``cursedelver`` is an extremely interactive curses-driven inspection engine that turns the terminal into a nearly-universal scientific workspace and mildly threatens the reign of print() debugging in Python. It auto-detects object types at runtime and launches dedicated TUI viewers with no GUI dependencies, which may be ideal for remote compute nodes, HPC clusters, Docker containers, or text-only development environments.

## Why `cursedelver`?

For scientists, researchers, and engineers working on:

- GPU servers over SSH
- air-gapped computers or HPC clusters
- long-running containers with no GUI stack
- embedded or headless environments
- CI pipelines
- remote debugging sessions

…visualizing data structures is usually painful or impossible. Cursedelver solves this by providing a composable, curses-native inspection ecosystem that covers the majority of scientific object types you’ll encounter.

This is a full exploration environment:  
not a debugger, not a viewer, but a terminal-native operating environment for data introspection.

## Capabilities

### 🔬 Object Inspector Dispatcher

Call:

```
delve(obj)
```

Cursedelver identifies the object’s shape, type, structure, and semantics, then launches a matching viewer.

Variously well-supported kinds of data include:

- DataFrames, CSV/TSV/XLSX
- NumPy arrays, ND-tensors, embeddings, volumes
- Matplotlib figures & axes
- PyTorch, Keras, and HF models
- NetworkX graphs, D3 node-link schemas
- Netlists (SPICE, Verilog) → circuitry as graphs
- HDF5-like trees
- GeoJSON, TIFF, raster layers
- Audio/timeseries (wav/flac/ogg)
- 3D meshes & pointclouds (obj/ply/stl/binvox)
- DICOM datasets
- Genomics sequence data
- Molecules & SMILES
- Jupyter notebooks
- SQLite DBs & Postgres descriptors
- Generic Python objects (fallback viewer)

Every viewer operates inside the terminal, with no graphical requirements.

### 📚 Terminal Notebook for Data Scientists

Cursedelver includes a terminal-native interface for:

- reading .ipynb files
- exploring cells, metadata, and content
- following references inside the notebook
- launching viewers for cell outputs

That means notebooks become usable on compute servers with no GUI.

### 🧠 ML/AI Model Introspection

Inspect:

- layer structures
- weights & shapes
- module hierarchies
- graph representations of neural nets
- Hugging Face Transformer internals

All inside a TUI, over SSH, without Jupyter or a browser.

### 🧬 Bioinformatics & Scientific Domains

Built-in inspectors for:

- genomic sequences (FASTA/GenBank)
- hierarchical file formats (HDF5-like trees)
- chemical structures (.mol / SMILES)
- DICOM medical images
- volumetric data and tensor viewers

### 🎨 ASCII Visualization Layers

Cursedelver includes several ASCII-based renderers:

- image previewers
- 2D and 3D rendering paths
- mesh/voxel visualizers
- graph diagrams
- waveform & spectrogram-like signal viewers
- figure viewers (matplotlib → ASCII raster)

These allow meaningful scientific visualization without graphics hardware.

### Navigation Model: Lenses, History, Provenance

Cursedelver provides a structural introspection engine (in-development):

- Explore object attributes, dict keys, indices, closures
- “Lenses” allow safe referencing & editing of sub-objects
- Undo/redo across navigation
- Apply transforms copy-on-write
- Return selected objects to IPython namespace
- Export or refine selections as code pipelines

This creates a terminal-native, interactive object browser comparable to a GUI scientific IDE — but entirely curses-driven.


## Usage

### Basic inspection

```
from cursedelvermeta import delve
delve(obj)
```

or, from the zipapp:

```
from cursedelver import delve
delve(obj)
```


### Inside pdb

Cursedelver installs new debugger commands:

```
(pdb) delve x
```

```
delver_breakpoint()
```


## Architecture

### Core Runtime (this module)

- Dynamic viewer dispatch
- History stack & object provenance
- Lens-based references (near future)
- Transform registry (near future)
- Consistent curses state management
- Encoding/decoding for Jupyter roundtrips
- IPython & pdb integration

### Viewer Layer (curses*)

Independent TUI modules for each domain:

- cursesDataFrame.py
- cursesGraph.py
- cursesMeshVoxel.py
- cursesNotebook.py
- cursesNeuralNetModel.py
- cursesHDF.py
- cursesGenome.py
- cursesSQLDB.py
- cursesTensor.py
- … and others.

The architecture is deliberately modular: add your own viewer with a few small detection predicates and a registration call.

## Adding Custom Viewers

```
from cursedelvermeta import register_viewer

def is_special(obj):
return isinstance(obj, MySpecialType)

def special_view(ctx, obj):
# your curses UI here
return ctx

register_viewer("myspecial", is_special, special_view)
```

## One-File .pyz Builder (and how notals fits in)

Cursedelver includes a small build script (`cursedelveronefiler.py`) that creates a single self-contained zipapp executable:

cursedelver.pyz


This .pyz contains everything needed to run cursedelver as one convenient file. The builder collects all `cursedelver*`, `curses*`, and (optionally) `notals*` modules, adds a CLI entrypoint, compresses the archive, and embeds basic build metadata (version + timestamp). This layout is intended for environments where installing Python packages or sprawling uncompressed source distributions isn’t convenient.

### Build

From the project root directory:

```
python3 cursedelveronefiler.py
```


This writes `cursedelver.pyz` to the current directory and marks it executable.

### Run

Use it very similarly to the normal CLI:

```
python3 cursedelver.pyz cube.obj
```

```
python3 cursedelver.pyz --delve sequence.fasta
```

```
python3 cursedelver.pyz --advertise
```

```
python3 cursedelver.pyz --version`
```

```
import sys
import zipimport

# Path to your .pyz file
sys.path.insert(0, 'cursedelver.pyz')
import cursedelver
```

### Directory Mode with notals

If the one-file builder bundles `notals`, or if a `notals.pyz` is sitting next to `cursedelver.pyz`, the tool gains directory-exploration support:


This launches `not-a-ls`, Cursedelver’s sister project: a small curses-based terminal file manager that provides structured directory browsing, fuzzy filtering, breadcrumb navigation, safe previews, a staging pouch for batch moves/copies, undo for filesystem operations, and optional project-aware actions for common development environments.

In other words:

- `cursedelver` handles files, objects, and data inspection: object world.
- `notals` handles directory navigation: file world.

When both are present, they work together automatically.

This makes the .pyz build a fully portable, zero-install tool suite for both file navigation and data introspection in headless or remote environments.

## Future Features

Several features are under active development to expand how Cursedelver inspects and manipulates data within the terminal. Highlights include:

### Lenses

Lenses will provide a structured way to reference and revisit specific parts of complex objects. A lens represents a stable path into a dataset such as a field inside a nested structure, a slice of a tensor, a subtree inside an HDF hierarchy, or a view of a DataFrame.  
Planned features include bookmarking lenses, applying them after reloads, exporting lens expressions as code, and navigating object history through lens paths.

### Transforms

Transforms will allow users to apply controlled mutations or derived views to objects. Examples include reshaping tensors, filtering tables, normalizing values, extracting model submodules, or converting formats.  
Transforms are designed to be reversible where possible and will integrate with the history stack so users can step forward and backward through applied operations.

### Additional Viewers

New domain viewers are planned for common scientific and engineering formats including more tensor types, additional network and graph structures, extended mesh and voxel formats, and lightweight table and log viewers.

### Integrated Help, Hints and Shortcuts

An improved in-UI help system is planned with searchable commands, viewer-specific hints, and quick access to lens and transform tools.

### Plugin Hooks

Preliminary work is in progress to allow custom viewers and transforms to be registered dynamically so domain-specific tooling can be added without modifying the core.

These features are in development and will evolve as Cursedelver’s inspection engine and viewer ecosystem grow.

### Session Freezing and Thawing

A lightweight world-state system is under development that will allow cursedelver sessions to be saved and restored. The prototype module handles a minimal “frozen dinner” format that captures the root object, workspace variables, selected module globals, and optional metadata using pickle. This makes it possible to preserve inspection state across runs or to share a reproducible snapshot of an object world.

Planned work includes integrating freezing and thawing with the curses inspector so UI state can be captured and reconstructed. This may include scroll positions, selection paths, viewer modes, open lenses, and navigation history. Together with lenses and transforms, frozen sessions will form the basis of repeatable exploration workflows and portable debugging artifacts.

### Collaborative Sessions

A shared inspection state system is planned that will allow multiple Cursedelver interfaces to view and follow the same object world. The current prototype maintains a registry of inspected objects, tracks the active selection, and propagates events such as object switches or history movements across multiple sessions. It does not implement networking. External transports like WebSockets, SSH tunnels, or notebook frontends are expected to attach by sending and receiving simple events.

When complete, several terminal windows or remote clients will be able to collaborate by navigating the same object tree, handing off focus, and observing each other's movements. This will support pair investigation, teaching, supervised debugging, and shared exploration of complex data structures. The collaborative layer is intentionally transport agnostic so it can be integrated into notebook servers, REPLs, or multiplexers without imposing a network protocol.


# Specific Viewer-by-Viewer Breakdown

## Viewer: Data Frame

The Data Frame viewer provides an interactive, curses-based interface for exploring tabular data directly in the terminal. It accepts Pandas DataFrames, NumPy arrays, and CSV paths. The viewer supports scrolling, column navigation, filtering, sorting, cell inspection, and safe clipboard exports, all without leaving the keyboard.

### Navigation

The viewport shows a slice of the DataFrame based on your terminal size. Use the arrow keys to move:

- **Up and Down** move across rows
- **Left and Right** move across columns
- Paging is automatic as you reach the viewport edges

The bar displayed on the first row shows the active slice and indicates selection mode state.

### Selection Mode

Press `s` to toggle selection mode. When enabled:

- A single cell becomes highlighted
- Movement keys adjust the highlighted cell rather than the scroll window
- Many commands operate on the selected cell, row, or column

Selection mode is off by default.

### Core Commands

- `q` quit the viewer
- `/` search across all columns and filter to matching rows
- `f` apply a Pandas query expression such as `age > 40` or `sex == 'male'`
- `S` sort by a column name (ascending)
- `x` reset to the original DataFrame
- `i` show info  
  - When not selecting: shape and name of the DataFrame  
  - When selecting: the cell value, type, and position
- `d` show descriptive statistics  
  - When not selecting: stats for the whole DataFrame  
  - When selecting: stats for the highlighted column

### Copy Operations

When selection mode is active, the following copy commands place data into an internal copy buffer and attempt to push it to the system clipboard if `pyperclip` is available:

- `v` copy the highlighted cell
- `r` copy the entire highlighted row (CSV formatted)
- `c` copy the highlighted column (CSV formatted)
- `a` copy the entire DataFrame (CSV formatted)

A brief blink animation confirms the operation.

### Searching and Filtering

- **Search (`/`)** performs a case-insensitive match across all columns and shows only rows containing the query.
- **Filter (`f`)** executes a Pandas query expression which allows richer conditions such as comparisons, string operations, category matching, and boolean logic. Filters and searches can be chained until reset.

### Sorting

Press `S` and provide a column name. The viewer sorts the DataFrame and resets the viewport to the top of the sorted results.

### Resetting

Press `x` to restore the DataFrame to its original state as it existed when the viewer opened.

### Special Notes

- The viewer calculates column widths dynamically to fit the terminal
- Viewports adapt to resizing
- All operations work on an in-memory copy of the DataFrame
- Results can be returned to the Delver context, enabling follow-on inspection of filtered or modified tables
- Clipboard functionality is optional and gracefully degrades when unavailable

The Data Frame viewer is intended to provide a comfortable terminal-native workflow for inspecting tabular data, diagnosing irregularities, and performing lightweight exploration without switching tools.


## Viewer: DICOM (ASCII)

Cursedelver includes a terminal-native DICOM viewer built entirely on curses. It loads uncompressed DICOM files through either `pydicom` (if installed) or a minimal internal parser, then presents them as pan- and zoom-able ASCII rasters. This allows inspection of medical images in fully headless or containerized environments where graphical tools are unavailable.

### Loading

You can open a DICOM file directly through the Delver CLI:

`cursedelver myscan.dcm`

or from inside a Delver session:

`delve("myscan.dcm")`


The loader returns a parsed dictionary containing metadata, raw tags, and decoded frames. The node explorer exposes these as a hierarchical tree.

### Core Viewer Features

- ASCII rendering of DICOM frames
- Live window and level adjustments
- Smooth panning and centered zoom
- Optional Floyd–Steinberg dithering for contrast in narrow terminal fonts
- Multi-frame navigation for studies with multiple slices
- Metadata popup showing both human fields and raw DICOM tags
- Export of the current slice to PGM
- Autofit camera for immediate full-image framing
- Works with only NumPy and curses (`pydicom` optional)

### Controls

#### Navigation

- Arrow keys pan
- `+` / `-` zoom in/out
- `[` / `]` go to previous/next frame

#### Window/Level

- `w` / `W` adjust window width
- `l` / `L` adjust window level

#### Display Options

- `d` toggle dithering
- `a` autofit image to screen

#### Metadata & Help

- `m` open metadata viewer
- `h` help popup

#### Export

- `S` save the current slice as an 8-bit PGM file

#### Exit

- `q` quit the viewer

### DICOM Parsing Notes

If `pydicom` is available, the viewer uses it for decompression and metadata interpretation. Otherwise, it falls back to a minimal local parser that handles:

- Explicit and implicit VR, little-endian
- Uncompressed pixel data
- 8-, 16-, and 32-bit allocation
- 12-bit packed CT frames

Frames are normalized to `float32` for display. Metadata is gathered into a simple dictionary, and raw tags are kept available for inspection.

## Viewer: Embeddings

The Embeddings Viewer lets you visualize high-dimensional data (such as text or numeric embeddings) using a 2D or 3D ASCII-based interface directly in the terminal. It supports embeddings computed by various backends like SentenceTransformers, FastText, UMAP, t-SNE, PCA, and more. The interactive curses viewer allows zooming, panning, rotation, and selection, and integrates seamlessly with Delver for further inspection of selected points.

### Features

- **Embedding Support**: Automatically detects and handles embeddings from models like SentenceTransformers, FastText, UMAP, t-SNE, PCA, and PyTorch Autoencoders.
- **2D/3D ASCII Visualization**: Visualize your data as points in a 2D or 3D space.
- **Zoom & Pan**: Use keyboard shortcuts to adjust the zoom level and move the view around.
- **Rotation (3D mode)**: Rotate the view in 3D to better explore the data’s structure.
- **Point Selection**: Click (with `SPACE`) to select a point in the visualization and view its details.
- **Clustering**: Automatically run KMeans clustering to group similar points together for easier exploration.
- **Search & Filter**: Search through the labels and filter points by text for targeted analysis.
- **Delver Integration**: Press `ENTER` to "delve" into a selected point (if `cursedelvermeta` is available) for a more in-depth inspection.

### Controls

#### Navigation:

- **Arrow keys**: Move the camera or rotate the 3D space.
- **+ / -**: Zoom in or out.
- **m**: Toggle between 2D and 3D modes.
- **p**: Switch projection method (PCA, UMAP, etc.).

#### Cursor Movement:

- **WASD**: Move the cursor in the 2D space.
- **[ / ]**: Adjust cursor step size for finer or coarser movement.

#### Point Selection:

- **SPACE**: Select the currently highlighted point.
- **ENTER**: Delve into the selected point (if applicable).
- **c**: Run KMeans clustering on the data and display the resulting clusters.

#### Search & Filter:

- **/**: Search points by label text.
- **f**: Filter points based on a query expression (e.g., `"label > 50"`).
- **S**: Sort points by label.

#### HUD Debug Info:

- Displays current zoom, pan, and cursor position.
- Shows projected 2D coordinates and details about the currently highlighted point.

### 2D vs 3D Mode

- In **2D mode**, the data points are displayed on a flat plane. This mode is best for quick exploration.
- In **3D mode**, the data is visualized in three dimensions, allowing for better spatial understanding of clusters or patterns. Rotate the view with the arrow keys to examine the data from different angles.

### Camera and View Controls

- **Zoom**: Adjust the zoom level to focus on specific areas of the data.
- **Pan**: Move the view around to explore different parts of the embedding space.
- **Rotation**: In 3D mode, use the arrow keys to rotate the view and explore the relationships between points from different angles.

### Clustering and Search

- **Clustering**: The viewer supports automatic KMeans clustering, allowing you to group similar points for easier navigation.
- **Search**: Quickly find specific points by label using the search functionality. Filter points based on labels with the `f` key, allowing you to narrow down your view based on custom queries.

### Delver Integration

If `cursedelvermeta` is installed, press `ENTER` to delve deeper into any selected embedding point. This opens the object in Delver for further exploration.

## Viewer: Genome Browser

The Genome Browser allows you to explore sequence data interactively in your terminal. It can load and display genomic data from FASTA and GenBank files, allowing you to inspect sequences, navigate through features, and analyze regions of interest, including performing translations and calculating GC content. The browser operates in both single-line and multiline modes for flexible viewing.

### Navigation

You can navigate through the sequence using the following controls:

- **Left/Right Arrow** or **h/l**: Move left/right by one base
- **Up/Down Arrow** or **j/k**: Scroll up/down by 10 bases
- **n/p**: Jump to the next/previous feature
- **f**: Jump to the selected feature

The browser will also highlight features within the sequence, allowing you to jump directly to them.

### Modes

You can toggle between several modes to focus on different types of information:

- **Sequence Mode (`s`)**: View the raw nucleotide sequence
- **Feature Mode (`d`)**: View detailed information about the currently selected feature (e.g., gene or exon)
- **GC Content (`g`)**: View the GC content for the current window of the sequence
- **Translation Mode (`t`)**: View the translated protein sequence for the selected region

Each mode provides relevant information for that type of analysis, and the display updates accordingly.

### Sequence Display

The sequence is shown in a window that adjusts dynamically to fit your terminal's size. It supports both single-line mode (where the sequence is shown in one continuous line) and multiline mode (where the sequence wraps across multiple rows). You can toggle between these modes using the **m** key.

- In **single-line mode**, the current base is highlighted with a `^` marker underneath.
- In **multiline mode**, the sequence is wrapped across multiple rows, and the cursor is positioned appropriately.

### Feature Inspection

Features (e.g., genes, promoters) are displayed in the sidebar and are selectable for more detailed inspection. You can:

- Navigate between features with **n** and **p**
- Jump to a specific feature with **f**
- View detailed information about a feature (such as its type, location, strand, and product) by selecting it

### Translation and Reading Frames

The Genome Browser supports translation of the nucleotide sequence into protein sequences. The sequence can be translated in one of six reading frames, corresponding to the six possible frames on the plus and minus strands.

- **1-6**: Select the translation frame
- **[ and ]**: Navigate to the previous/next frame
- **t**: Display the translated protein sequence for the current window in the selected frame

### Search and Navigation

To search the sequence, press **/** and enter your search term. The browser will highlight all occurrences of the term in the sequence and allow you to jump between them using **Enter** (to repeat the search) or navigate to the next/previous hit using **n/p**.

### Key Commands

Here are the essential key bindings for interacting with the Genome Browser:

#### Navigation:
- **h/l**: Move left/right
- **j/k**: Scroll up/down
- **n/p**: Next/previous feature
- **f**: Jump to the selected feature
- **g**: Show GC content for the current window

#### Mode Switching:
- **s**: Sequence mode
- **t**: Translation mode
- **m**: Toggle multiline mode
- **d**: Feature detail view

#### Search & Navigation:
- **/**: Search sequence
- **Enter**: Repeat search
- **q**: Quit

#### Help:
- **H**: Show help

## Viewer: GeoJSON & GeoTIFF

The Geo Viewer in Cursedelver provides a terminal-based interface for visualizing geographical data, specifically GeoJSON and GeoTIFF formats. It enables you to pan, zoom, measure distances, and toggle visibility of layers directly in your terminal using simple keybindings and intuitive commands.

### Supported Formats

- **GeoJSON**: Supports points, lines, polygons, and multipolygons.
- **GeoTIFF**: Displays raster data from uncompressed TIFF files.

### Controls and Navigation

- **Pan**: Use the arrow keys to move the view (left, right, up, down).
- **Zoom**: Zoom in with `+` or `=`, zoom out with `-`.
- **Flip**: Reverse the ASCII ramp with `r`, flip the X-axis with `x`, and flip the Y-axis with `y` for more flexible viewing.

### Layer Visibility

If multiple layers are loaded, toggle their visibility using the `l` key. Layers will be drawn in the order they are loaded, with the currently active layer highlighted in the HUD.

### Measurement Mode

Press `m` to toggle measure distance mode. This allows you to select two points on the map and see the distance between them. Points are marked with **A** and **B**, and the distance is displayed at the top of the screen.

### Information and Help

- **Show Info**: Press `i` to see information about the current layer or selected cell. The selected cell’s value and type will be shown when in selection mode.
- **Help**: Press `h` to toggle the help text, which shows keybindings and control options.

### HUD

The Heads-Up Display at the bottom shows key information about the current view, including:

- Zoom level
- Current center coordinates (cx, cy)
- Active layer name
- Flip states for the ASCII ramp and X/Y axes

### Drawing Primitives

- **GeoJSON Points**: Represented as `*`.
- **GeoJSON Lines**: Rendered as connected `.` characters.
- **GeoTIFF Raster**: Visualized using scaled ASCII characters, with the option to reverse the color ramp for better contrast.

### Key Commands

- `[↑↓←→]`: Move the camera (pan)
- `[+] [-]`: Zoom in/out
- `[r]`: Reverse ASCII ramp
- `[m]`: Toggle measurement (distance between two points)
- `[l]`: Toggle layer visibility
- `[i]`: Show information about the selected point or layer
- `[h]`: Toggle help
- `[q]`: Quit the viewer

## Viewer: Graph

The Graph Viewer offers an interactive, curses-based visualization of graphs with nodes and edges. It supports different graph types like simple, directed, multi, and hypergraphs. The viewer allows for exploring node relationships, inspecting edge properties, and even editing the graph's structure—perfect for tasks like debugging graph-based algorithms or visualizing network data directly in the terminal.

### Navigation

Use the following keys to navigate and explore the graph:

- **TAB**: Select the next node in the graph
- **ENTER** or **SPACE**: Toggle between moving the currently selected node or the whole graph
- **Arrow keys** (↑, ↓, ←, →): Move the currently selected node (when in move mode) or the entire graph (when not in move mode)

### Editing the Graph

- **n**: Add a new node to the graph, placed next to the currently selected node
- **e**: Create an edge between two nodes. You can specify the edge type (simple, directed, multi, hyper) and the nodes that it connects
- **x**: Delete the currently selected node along with any edges connected to it
- **d**: Delete an edge between two specified nodes
- **m**: Add metadata to the currently selected node by specifying a key-value pair

### Information and Visualization

- **i**: Show information about the currently selected node, including its name, position, velocity (if moving), and any associated metadata
- **d**: Display the descriptive statistics for the selected node or edge
- **q**: Quit the graph viewer

### Special Features

- **Force Layout**: The graph layout is automatically adjusted using a force-directed algorithm, which arranges the nodes and edges dynamically. Toggle this feature on and off with `SPACE`. This simulates physical forces that push nodes apart (repulsion) and pull them together based on edge connections (attraction).
- **Hyperedges**: The viewer also supports hyperedges that connect more than two nodes at once. These edges are drawn as connections between a set of nodes, and their interactions are handled differently in the force layout.

### Node Inspector

When a node is selected, a side panel provides detailed information, including:

- Node name
- Position (x, y)
- Velocity (vx, vy)
- Any custom metadata associated with the node
- A list of edges connected to the node

### Visual Controls and Styling

The graph's visual appearance is configurable, with different colors for nodes, edges, and selected items. The viewer uses basic symbols (like `+`, `|`, `-`, and `>` for edges) to draw the graph in ASCII art.

Nodes and edges are drawn based on their type:

- **Simple edges**: Undirected edges connecting two nodes
- **Directed edges**: Edges with arrows pointing from one node to another
- **Multi-edges**: Multiple edges connecting the same two nodes, drawn with an offset
- **Hyperedges**: Edges that connect more than two nodes, visualized as a set of connected nodes

### Summary of Key Commands

| Action                        | Keys               |
| ----------------------------- | ------------------ |
| Select next node              | `TAB`              |
| Toggle move mode              | `ENTER` or `SPACE` |
| Move node up/down/left/right  | Arrow keys         |
| Add a new node                | `n`                |
| Create an edge                | `e`                |
| Delete selected node          | `x`                |
| Delete an edge                | `d`                |
| Add metadata to node          | `m`                |
| Show node info                | `i`                |
| Display node statistics       | `d`                |
| Toggle force layout           | `SPACE`            |
| Quit the viewer               | `q`                |

## Viewer: Hierarchical Tree & Treemap

The Hierarchical Tree & Treemap viewer provides an interactive interface for exploring complex nested data structures in a tree-like format, with options to view as a traditional tree or as a visually appealing treemap. It supports hierarchical datasets like HDF5, MAT files, or any other object that can be represented as a tree of nodes, each potentially containing children, arrays, or other data types.

### Modes

The viewer offers two main modes for inspecting the data: **Tree Mode** and **Treemap Mode**. You can switch between these modes using simple keyboard shortcuts.

#### Tree Mode

In **Tree Mode**, data is visualized as a nested tree structure. Each node can represent an object, array, or group, with child nodes that you can navigate through. This is ideal for exploring deeply nested structures and inspecting individual elements.

- **Up/Down arrows**: Move through the nodes in the tree.
- **Enter/Return**: Enter a selected node if it has children (or inspect if it's a leaf node).
- **Tab**: Switch to Treemap Mode.
- **u**: Move up to the parent node if possible.
- **q**: Quit the viewer or return to the previous mode.

**Name, Type, Shape**: The properties of the current node are displayed on the right side of the screen, including its name, type (e.g., array, dict), and shape (for array-like nodes).

Nodes are represented with indented names, with deeper nodes appearing further indented. Each node is clickable, allowing for inspection of data, especially for leaf nodes that contain actual values.

#### Treemap Mode

In **Treemap Mode**, hierarchical data is represented visually using rectangular blocks. Each block corresponds to a node, and the size of each block is proportional to the "weight" (size, or number of children) of the node. This mode offers a bird’s-eye view of the data structure, making it easier to spot larger or more complex sections of the hierarchy.

- **Arrow keys**: Move through the treemap.
- **Enter/Return**: Open a selected node (or inspect a leaf).
- **Tab**: Switch to Tree Mode.
- **g**: Toggle the grid on or off for better visualization of the blocks.
- **u**: Move up to the parent node.

In **Treemap Mode**, nodes with more children or larger datasets occupy larger areas in the visual grid. This allows for quick comparison of sizes within the data.

### Special Features

- **Zoom and Navigation**: Both Tree and Treemap modes support smooth scrolling and navigation. You can use arrow keys to scroll through the data, while paging with **PgUp/PgDn** lets you jump through large datasets.
- **Node Properties**: In both modes, details about the currently selected node are displayed in the sidebar, including its name, type, shape (if applicable), and a preview of the value (if it's a leaf node).
- **Data Inspection**: For nodes containing numerical or string data, you can inspect the underlying values. In **Tree Mode**, you can view the values of selected nodes, while in **Treemap Mode**, data is previewed when you select a block.

### Interactive Controls:

- **Transposition (`t`)**: Toggle data transposition for array-like nodes.
- **Shading (`h`)**: Enable/disable shading for numerical data to provide a heatmap-like view.
- **Copy to Clipboard**: Select and copy values or entire rows/columns from array-like nodes into the system clipboard.
- **Customizable Labels**: In **Treemap Mode**, node labels are dynamically shortened using the `soften_name` function, adjusting based on the node's depth in the tree.

### Data Types Supported

- **Arrays**: Supports viewing NumPy arrays, with statistics like min, max, mean, standard deviation, and percentiles displayed. Numeric arrays are color-coded for better readability.
- **Dictionaries**: Nested dictionaries are visualized as trees, with each key representing a child node.
- **Lists/Groups**: Lists are represented as groups of nodes, which can be expanded and navigated similarly to dictionaries.

## Viewer: Matplotlib Figure

The Matplotlib Figure viewer allows you to explore and interact with plots in the terminal using ASCII art or vector-style rendering. It offers zoom, pan, dithering, and toggling between rendering modes for an engaging, text-based exploration of your plots.

### Key Features and Controls

#### Navigation and Zooming

- **Arrows (↑↓←→)**: Pan the plot by moving the view in the corresponding direction.
- **+ and -**: Zoom in and out centered around the current position.
- **a**: Autofit the plot to your terminal window, adjusting the zoom and position automatically to fit the entire plot.

#### Viewing Modes

- **v**: Toggle between "raster" mode (ASCII art representation) and "vector" mode (drawn with characters). Raster mode uses dithering for smoother transitions between pixel values, while vector mode uses direct plotting of data points and lines.

#### Dithering

- **d**: Enable or disable Floyd-Steinberg dithering for the raster mode, improving the visual smoothness of grayscale transitions.

#### Information and Status

- **d**: Show detailed stats or descriptive information about the plot (only in raster mode).
- **i**: Display metadata about the plot, such as the shape and type of data.

#### Exit and Reset

- **q**: Quit the viewer.

### Modes and Operations

The viewer switches between two modes:

#### Raster Mode

In **raster mode**, the plot is converted into an ASCII grid, with pixels represented by characters from the set `.:-=+*#%@`. Dithering can be enabled for smoother transitions between colors and shades, making this mode ideal for simple and small plots.

- **Zoom and Pan**: The plot can be zoomed and panned by adjusting the view in the terminal.
- **Grayscale ASCII**: The plot is converted to grayscale, with characters representing pixel brightness.

#### Vector Mode

In **vector mode**, data is plotted as individual points and lines using ASCII characters to draw the plot. This mode offers a more precise visualization for plots with many data points or lines.

- **Zoom and Pan**: Vector plots are zoomed and panned without distortion or dithering.
- **Line and Point Plotting**: Data points and lines are drawn using the `*` character, and the plot is updated in real-time as you interact.

### Example Workflow

- **Zoom and Pan**: Navigate around the plot using the arrow keys, and zoom in and out using the `+` and `-` keys.
- **Switch Modes**: Toggle between raster and vector modes using the `v` key.
- **Dithering**: Enable or disable dithering in raster mode with the `d` key for smoother visual transitions.
- **Autofit**: Use `a` to automatically adjust the plot to fit your terminal window size.
- **Exit**: Quit the viewer anytime using `q`.

## Viewer: 3D Model

The 3D Model viewer in Delver offers a flexible and immersive way to explore 3D objects and voxel data right from the terminal. It supports multiple formats including OBJ, PLY, STL, NPY (points), and BINVOX (voxels). You can rotate, move, zoom, and adjust shading modes in real-time, all without leaving your terminal window.

### File Formats Supported

- **Mesh formats** (vertices and faces): OBJ, PLY, STL (binary and ASCII)
- **Point Cloud**: NPY (with a Nx3 shape)
- **Voxel Grid**: BINVOX and NPY (3D grid)

### Camera Controls

- **[Arrow keys]**: Rotate the view (up, down, left, right)
- **[WASD/QE]**: Move the camera (forward, backward, left, right, up, down)
- **[+ / -]**: Zoom in or out
- **[Space]**: Spin the model automatically (toggle)
- **[P]**: Toggle between perspective and orthographic projection

### Shading Modes

You can toggle between different shading styles for visualizing your models:

- **Point Mode**: Displays the model as a collection of points.
- **Wireframe Mode**: Displays the model as a wireframe, showing only edges between vertices.
- **Shaded Mode**: Applies basic shading based on surface normals, giving the model a more realistic appearance.
- **Voxel Mode**: Visualizes voxel data, representing the model as a grid of 3D blocks.

To change the shading style:

- **[M]**: Cycle through the rendering modes: Point, Wireframe, Shaded, and Voxel.
- **[T]**: Toggle between different shading styles: ASCII, Block, and Braille for better visual representation in a terminal.

### Navigation and Movement

- **[Arrow keys]**: Rotate the model by adjusting the yaw and pitch axes.
- **[WASD]**: Move the camera locally along the X, Y, or Z axes (forward, backward, left, right, up, and down).
- **[Q/E]**: Move the camera up and down.
- **[Z/X]**: Adjust the camera's roll (rotation along the Z-axis).

### Model Interaction

- **[Space]**: Toggle auto-rotation for the model.
- **[R]**: Reset the camera position and zoom level.
- **[O]**: Open a new model file via a file dialog in the terminal.
- **[Q/Esc]**: Quit the viewer.

### Control Hints

At the bottom of the screen, you'll see hints for key actions:

- **[Arrows]**: Rotate the view
- **[WASD/QE]**: Move the camera
- **[+] / [-]**: Zoom in / Zoom out
- **[M]**: Change Mode (Point, Wireframe, Shaded, Voxel)
- **[T]**: Change Shading (ASCII, Block, Braille)
- **[Space]**: Toggle Spin
- **[R]**: Reset Camera
- **[O]**: Open a new model
- **[Q/Esc]**: Quit

### Special Features

- **Auto-rotation**: Toggle continuous rotation with the **[Space]** bar. This is useful for getting an overall view of your model from all angles.
- **Shading with Braille**: If you prefer a "finer" representation of the model, you can switch to the Braille Shading Mode. 

### Camera Movement Speed

- **[.]**: Increase camera movement speed.
- **[,]**: Decrease camera movement speed.

### Opening New Models

You can load a model interactively by entering a file path, or generate demo models:

- **[O]**: Enter a new file path to load a model directly from the terminal.
- **--demo**: Generate and view a basic shape, sphere, or voxel model. Use `--demo` with options like `basic`, `sphere`, or `voxel`.

### Rendering Quality

- **[+] / [-]**: Adjust zoom level for better perspective in both orthographic and perspective modes.

## Viewer: Molecule

The Molecule viewer provides an interactive terminal-based interface for visualizing and exploring molecular structures in 2D, directly from SMILES strings or MOL files. It supports basic bond types, aromaticity, and atomic representations, and allows you to navigate through multiple molecule files with ease.

### Navigation

The molecule viewer supports the following keyboard controls for navigation:

- **Arrows** or **a / d**: Navigate to the previous or next molecule in the list
- **q**: Quit the viewer
- **ESC**: Also quits the viewer

### Molecule Rendering

Atoms are displayed using single-letter representations (e.g., **C** for Carbon, **O** for Oxygen), and bonds are visualized using ASCII characters:

- **-** for single bonds
- **=** for double bonds
- **#** for triple bonds
- **:** for aromatic bonds (when aromaticity is detected)

### SMILES and MOL File Support

You can provide molecule files in the following ways:

- **SMILES strings**: Simple text representations of molecules (e.g., `'CCO'` for ethanol, `'c1ccccc1'` for benzene).
- **MOL files**: Structural file formats for molecules. The viewer supports both V2000 and V3000 formats.

The viewer attempts to load each molecule, displaying it graphically in ASCII format. If the molecule is invalid or cannot be parsed, an error message will appear at the top of the terminal.

### 2D Layout

The molecule is displayed using basic 2D coordinates, with atoms placed in a force-directed layout. Bonds are drawn according to the calculated positions of atoms.

The viewer uses a scaling factor to fit the molecule within the terminal's dimensions, ensuring the structure is visible even for larger molecules.

### Interactive Features

- **Ring Detection**: The viewer detects and places common ring sizes (e.g., 5 or 6 atoms) in a circular layout first, followed by placing the rest of the atoms.
- **Force-directed Layout Optimization**: A simple spring-force model is used to optimize the atom positions, helping to prevent overlapping atoms and improving layout readability.

### Error Handling

If the viewer cannot load or parse a file, it displays an error message and skips to the next molecule in the list. This helps streamline the navigation when dealing with multiple molecules.

### Clipboard Support

While in the molecule viewer, you can use copy operations to export relevant information from the structure. If `pyperclip` is available, the molecule data can be copied to the system clipboard for use in other applications.

## Viewer: Netlist

The Netlist Viewer provides an interactive terminal interface for browsing and inspecting electronic circuit netlists. It supports both SPICE and Verilog formats, displaying components and their interconnections in a graphical, ASCII-style layout. You can explore a full netlist or focus on subgraphs of connected components, nets, or paths, all while navigating through the graph with zoom and pan controls.

### Navigation and Interaction

- **j/k**: Move between components in the netlist
- **w/a/s/d**: Pan the camera view in four directions
- **+ / -**: Zoom in and out
- **f**: Switch to full netlist view (all components and nets visible)
- **i**: View the fan-in cone of the selected component (all components feeding into it)
- **o**: View the fan-out cone (all components driven by it)
- **p**: Path search mode. Press **p** on a source component, then on a target component, to see the shortest path between them.

### Visual Representation

- **Components** are shown as rectangular boxes with their names and types.
- **Nets** are represented by `*` symbols, indicating the connection points.
- **Edges** between components and nets are drawn as lines connecting the respective points.

### Path Mode

In **Path Mode**:

1. First, press **p** to set a source component.
2. Then, move to the target component and press **p** again to see the shortest structural path between them.

The path is displayed as a sequence of components and nets connecting the two points.

### Mode Switching

The viewer allows you to switch between different modes:

- **FULL**: View the entire netlist.
- **FANIN**: View the components feeding into the selected component.
- **FANOUT**: View the components driven by the selected component.
- **PATH**: A temporary mode to explore the shortest path between two components.

### Key Commands

- **q**: Quit the viewer
- **j/k**: Navigate through components
- **w/a/s/d**: Pan the view
- **+ / -**: Zoom in or out
- **f**: Full netlist view
- **i**: Show fan-in cone of selected component
- **o**: Show fan-out cone of selected component
- **p**: Shortest path search (two-step process)

### Rendering and Layout

The netlist is visualized using a simple Sugiyama-style layered layout for components and nets. Components are arranged with respect to their connections, and the camera allows zooming and panning across the layout. The **ASCIINetlistCameraRenderer** takes care of rendering the components and edges in the terminal.

### Special Features

- **Fan-in and Fan-out Cones**: Quickly explore upstream and downstream components in the netlist with simple commands.
- **Pathfinding**: Explore connectivity between two components using the shortest path, visualized directly in the terminal.

### Example Use Case

Run the viewer on a SPICE or Verilog file to explore the electrical connections. Use the arrow keys to browse components, toggle zoom, and quickly identify the paths that connect various components within the netlist.

## Viewer: Neural Network Model

The Neural Network Model Viewer offers an interactive way to explore the architecture and operations of deep learning models directly in the terminal. It is particularly suited for inspecting PyTorch, TensorFlow, and HuggingFace models, but can be extended to other frameworks as well. The viewer allows you to traverse model layers, visualize activations and gradients, compute FLOPs (floating-point operations), and even edit model parameters dynamically.

### Overview

- **Interactive Model Navigation**: Visualize the model's structure, including layers and their connections.
- **Activation and Gradient Viewing**: Inspect activations and gradients for individual layers.
- **FLOP Calculation**: Compute the number of floating-point operations (FLOPs) for each layer and the total model.
- **Model Tree View**: Navigate the model layers in a tree-like structure, enabling easy exploration.
- **Dynamic Layer Editing**: Modify layer parameters or edit the source code directly from within the viewer.
- **Model Diagram**: Export the model architecture as an ASCII diagram, Graphviz, or TikZ for publication.

### Navigation

- **Arrow Keys**: Use the up and down arrow keys to move through the model layers.
- **Enter**: Open a detailed view of the selected layer, including its properties, source code, and parameters.
- **s**: Toggle between normal view and selection mode, where you can inspect individual cells, rows, or columns.
- **q**: Exit the viewer.

### Model Operations

- **View Model Tree**: See the model's hierarchical structure, showing each layer's name, type, and parameter count.
- **View Layer Details**: Press **Enter** to open the detailed view of a layer, showing its input/output shapes, parameter count, and source code (if available).
- **Compute FLOPs**: Press **f** to calculate and display the floating-point operations for a given layer.
- **View Activations**: Press **a** to view activations for the selected layer. This displays the output tensor and can show 3D or 2D data depending on the layer's output.
- **View Gradients**: Press **g** to inspect gradients for the selected layer after backpropagation.
- **Export Graph**: Press **D** to visualize the model as an ASCII diagram of its layer structure.

### Special Features

- **Activation & Gradient Hooks**: Attach hooks to layers for real-time inspection of activations and gradients. This is useful for debugging and optimizing the model.
- **Editable Layer Parameters**: Modify parameters interactively for layers, including weights, biases, or hyperparameters, and see the effect on the model immediately.
- **Export Diagrams**: Visualize the model architecture in Graphviz or TikZ format for inclusion in research papers or presentations.

### Commands for Layer Inspection

- **e**: Edit the source code of a layer directly from the viewer. This opens the layer’s source code in the editor specified by the environment variable **EDITOR**.
- **m**: Edit layer parameters (e.g., changing the number of units in a dense layer).
- **f**: Calculate FLOPs for the selected layer and view the total model FLOPs.
- **L**: Run a dummy forward pass through the layer to gather input/output shapes, useful for debugging shapes.

### Diagrams and Exports

- **t**: Export the model architecture as a TikZ diagram (LaTeX).
- **g**: Export the model architecture as a Graphviz DOT file for further visualization.

### Future: Live Streaming of Activations & Gradients

There is ongoing development for live activation streaming to continuously update the model's activations and gradients in real-time. This will provide dynamic feedback during training, enabling interactive analysis of the model's behavior throughout the training process.

## Viewer: Jupyter Notebook (TUI)

The Jupyter Notebook Viewer is a terminal-based interface that allows you to interact with Jupyter Notebooks in a curses environment. This provides a way to run code cells, view results, edit the notebook, and explore outputs—all from within the terminal. You can navigate the cells, run code, inspect outputs, and even dive into the underlying objects with Delver-style introspection.

### Navigation and Cell Execution

- **Up/Down Arrow**: Move through the cells.
- **Enter**: Run the active code cell. The output, execution time, and result will be displayed below the cell.
- **Shift+Enter**: Execute the active code cell and move to the next one.
- **e**: Edit the active code cell.
- **m**: Toggle between code and markdown cell types.

### Output and History

- **o**: View the output of the active cell. This includes both stdout/stderr and any visual outputs (like plots).
- **I**: View the inspector for the active cell, displaying all captured globals and locals after the cell has been executed.
- **H**: Browse through the run history. You can view previous outputs, execution times, and other details for past cells.

### Cell Management

- **a**: Add a new code cell below the active cell.
- **x**: Delete the active cell.
- **s**: Save the notebook. The filename can be changed, and the notebook will be saved in .ipynb format.
- **d**: Open Delver-style introspection on the result of the active cell. This allows you to inspect the top-level object returned by the cell in more detail.

### Code Execution and Kernel Interaction

Each code cell is executed in a persistent Python kernel running in a subprocess. The output is captured, and both the result and any error messages are shown in the terminal. Code can be executed safely with the kernel being isolated to avoid unintended side effects. You can also capture and render plots within the notebook cells using the `capture_plot` function.

### Saving the Notebook

The notebook can be saved to a new `.ipynb` file at any time with the **s** key. The notebook is saved with all cells, outputs, and results in the Jupyter standard format, allowing it to be opened again later in any standard Jupyter environment.

### Special Features

- **Delver Integration**: Once a cell has been executed, its output (or the result) can be introspected using Delver. You can access detailed inspection views for any object generated during notebook execution.
- **Plot Capture**: When code produces visual outputs (like with matplotlib), those plots can be captured and displayed directly in the terminal using **chafa** for ASCII rendering.

This viewer provides an intuitive way to work with notebooks without needing a full graphical environment, perfect for when working over SSH or in containers where GUI-based tools are not available.

## Viewer: Timeseries / Waveform

The Timeseries Viewer allows you to explore waveform data in the terminal, supporting both time-series inspection and real-time interactive controls. This viewer can handle raw data arrays, as well as standard audio formats (e.g., WAV). You can explore your data by navigating through channels, adjusting time zoom, and inspecting different representations such as waveforms, envelopes, or spectrograms.

### Core Controls

- **← →**: Scroll horizontally across the time series
- **+ =**: Zoom in on the time axis
- **-**: Zoom out on the time axis
- **↑ ↓**: Adjust the amplitude of the waveform
- **e**: Toggle the envelope view
- **s**: Toggle the spectrogram view
- **c**: Switch channels (for multi-channel signals)
- **q**: Quit the viewer

### Viewing Modes

The viewer offers three modes for inspecting time-series data:

- **Waveform**: Displays the raw time-series data.
- **Envelope**: Shows the envelope of the signal (the outer peaks), which is useful for seeing overall signal trends.
- **Spectrogram**: Provides a visual representation of the signal’s frequency content over time. The spectrogram is based on FFT analysis and can reveal patterns not immediately visible in the waveform.

Use the **e** key to toggle the envelope view, and **s** for the spectrogram view. By default, the waveform view is shown.

### Navigation

- **Scrolling**: Use the arrow keys to scroll through the signal. The horizontal scroll moves in chunks relative to the window width, so you can quickly navigate large data.
- **Zooming**: Use **+** or **=** to zoom into a section of the signal, and **-** to zoom out. Zooming adjusts the width of the displayed window of data, letting you focus on specific time intervals.
- **Amplitude Adjustment**: The **↑** and **↓** keys adjust the amplitude of the signal, allowing you to zoom in or out vertically to better view small details or large variations.

### Multi-Channel Signals

For signals with multiple channels (such as stereo or multi-track data), use the **c** key to cycle through channels. The current channel will be indicated in the status bar at the bottom.

### Status Information

The bottom row of the terminal provides a status line showing:

- Current channel
- Time range (in seconds)
- Amplitude setting
- Current mode (waveform, envelope, or spectrogram)
- Quick reference for controls (scroll, zoom, change channel, etc.)

### Waveform Representation

The waveform is rendered using ASCII characters. A higher density (**█**) represents the signal’s amplitude at that point, while the lower densities (**.:-=+*#%@**) show less variation.

The envelope view uses vertical bars (**│**) to outline the signal's peaks and troughs over time.

### Spectrogram

The spectrogram uses a range of ASCII characters (**▁▂▃▄▅▆▇█**) to represent frequency magnitude.

- Darker blocks represent higher frequencies, while lighter ones show lower frequencies.
- Spectrograms are useful for identifying periodic patterns, sudden events, or other frequency-based characteristics in the signal.

### Interactivity

This viewer is interactive, allowing you to adjust the display in real-time and providing an immediate visual representation of your changes. The interface is designed for easy use in a terminal, even without GUI support.

## Viewer: SQL Database

The SQL Database Viewer allows you to inspect the schema and data of both SQLite and PostgreSQL databases from the terminal. It presents the database in a tree structure, where you can navigate through tables, views, and run custom queries, all in an interactive curses-based interface.

### Database Navigation

The viewer loads and displays the schema in a tree structure, where each database (db) node has child nodes representing tables and views. The following operations are available:

- **Arrow keys (↑↓)**: Navigate between tables, views, and database nodes.
- **Enter (↵)**: Open the selected table or view to inspect its data.
- **i**: Show schema information for the selected table or view.
- **/**: Run an arbitrary SQL query against the database.
- **q**: Quit the viewer and exit the program.

### Commands and Actions

- **Navigation**: Use the ↑ and ↓ arrow keys to move through the nodes.
- **Open Table/View**: Press **Enter** to open the selected table or view and view its rows in a tabular format.
- **Show Schema**: Press **i** to display schema information for the selected table or view. It shows column names, types, constraints (e.g., NOT NULL, PK), and defaults for SQLite. For PostgreSQL, it will display column names, data types, nullability, and defaults.
- **Run SQL Query**: Press **/** to bring up a command prompt where you can enter a SQL query to be executed against the database. The results are shown in a DataFrame viewer for easy inspection.
- **Quit**: Press **q** or **Esc** to exit the viewer.

### Special Features

- **SQL Query Execution**: You can write and execute any SQL query in the **/** mode. This is useful for custom exploration or more complex data manipulations directly in the terminal.
- **DataFrame Inspection**: When a table or view is opened, the results are automatically displayed as a Pandas DataFrame, making it easy to filter, sort, or interact with the data using the built-in DataFrame viewer.
- **Multi-Database Support**: The viewer supports both SQLite and PostgreSQL databases. Depending on the database type, it uses the appropriate methods for introspection and querying.

### Example Workflow

**Inspect the database schema:**

1. Start by navigating through the tree using the ↑ and ↓ arrow keys to explore the database structure.
2. Select a table or view and press **Enter** to load its data.

**Explore the data:**

1. Open a table or view, which will display up to 10,000 rows from the database.
2. You can sort or filter the data using the DataFrame viewer's built-in features (e.g., **f** to filter by column values).

**Run SQL queries:**

1. Press **/** to run SQL queries on the database. For example, you could run a query like `SELECT * FROM users WHERE age > 30`.
2. The results will be shown in a DataFrame format for easy navigation.

**View schema details:**

1. Press **i** to view detailed column information for the selected table or view.

### PostgreSQL vs SQLite

- **SQLite**: The viewer uses `PRAGMA table_info()` for SQLite schema introspection and supports basic SQL querying.
- **PostgreSQL**: The viewer connects using **psycopg2** and uses the `information_schema` to retrieve column details, including nullable and default values.

### Setup

To use this viewer, ensure that:

- **SQLite**: A valid `.sqlite` or `.db` file is provided for the SQLite database.
- **PostgreSQL**: The correct credentials and connection information are provided (host, database, user, password, and optionally port).

### Exit and Return

After viewing data, schema, or running queries, you can navigate back to the main tree structure or exit the viewer by pressing **q** or **Esc**.

## Viewer: Tensor

The Numeric Tensor viewer in Delver is designed for interactive exploration of multi-dimensional arrays (e.g., NumPy arrays). It allows users to explore tensor data, navigate through slices, visualize projections, and inspect individual elements directly from the terminal. The viewer supports viewing high-dimensional data, such as matrices, tensors, and other numerical data structures.

### Viewing Modes

The viewer operates in two main modes:

- **Slice Mode**: This mode lets you view slices of a tensor along a specific axis. You can navigate through the tensor, adjust the depth, and view each slice as you move through it. It's ideal for exploring the entire range of data along a chosen dimension.
- **Perspective Mode**: This mode displays multiple slices of the tensor in a 3D-like fashion, providing a depth view. You can see adjacent slices of the tensor stacked on top of each other, offering a multi-layer perspective of the data.

### Key Commands

- **↑, ↓, ←, →**: Move the cursor within the current slice.
- **]**: Move to the next slice along the depth axis.
- **[**: Move to the previous slice along the depth axis.
- **3**: Switch to Perspective Mode for a 3D-like view.
- **p**: Toggle Projection mode, showing the value or bar representation of the tensor at each depth.
- **a**: Choose the axes for viewing with an interactive picker. The axes can be adjusted at any time.
- **q**: Quit the viewer.
- **t**: Toggle Transparency mode, adjusting how the slices are rendered (e.g., blending, ghosting).
- **s**: Toggle Shadowing for enhanced visual depth, adding shadow effects to the tensor layers.

### Projection Mode

In **Projection Mode**, the viewer displays the tensor data at each depth level using different visual representations:

- **Full**: Displays the raw values at each depth.
- **Ghost**: Shows the values as a shaded bar representing the magnitude of the tensor values.
- **Outline**: Displays values as symbols or characters representing the data magnitude.
- **Blend**: Blends values across layers, showing a smooth transition.

### Axis and Depth Navigation

- **Depth Navigation**: The viewer allows you to move through slices along a specific axis. By pressing **]** or **[**, you can move up and down along the depth axis of the tensor.
- **Axis Selection**: You can adjust which axes you are viewing by pressing **a** to select the row, column, and depth axes interactively. This allows you to explore different views of the tensor data by changing the dimensions in focus.

### Slicing, Zooming, and Navigation

The viewer supports zooming in and out of tensor slices by adjusting the row and column offsets. You can use the arrow keys (↑, ↓, ←, →) to scroll through the data, while the axes picker allows switching between dimensions interactively.

### Shadow and Transparency Effects

In **Perspective Mode**, you can enable shadow effects (**s**) to enhance depth perception, and adjust transparency modes (**t**) for various visual effects on the tensor layers. These settings allow you to customize the visual presentation based on your preferences or the nature of the data being visualized.


## Possibly Future Standard Viewers

Considered future viewers for Delver include:

- **PDF Viewer**: Navigate, dissect, search, and mixed vector-raster render PDF documents and pages within the terminal.
- **JSON Viewer**: Inspect and explore JSON files with a structured, searchable view and affect interesting transforms.
- **Parquet Viewer**: Explore Parquet files for efficient columnar data browsing, probably with substantial lazy-loading.

## Viewer Maturity and Current Status

All viewers in Delver are currently at a (very) early stage of maturity. While the fundamental types and concepts behind these viewers are becoming more solidified, many of the features and functionalities are still in development. Specifically, the **DICOM**, **Netlist**, **Mesh**, and **Molecule** viewers are particularly unsuitable for anything approaching real work.

At this stage, the project serves more as a proof of concept for **ASCII camera rendering** and **viewport graphics**, showcasing the potential for displaying complex data structures and visualizations in terminal-based environments. While the viewers demonstrate the possibilities of terminal-based data inspection, they are not yet ready for production use or large-scale practical applications.

