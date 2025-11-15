def idf(df, dfi=locals(), cm=None):
    import pandas as pd
    import curses as cs
    import numpy as np

    # Accept DataFrame, NumPy array, or CSV path
    if isinstance(df, pd.DataFrame):
        df = df
    else:
        try:
            df = pd.DataFrame(df if isinstance(df, np.ndarray) else pd.read_csv(df))
        except Exception:
            raise ValueError("Unable to process the provided data into a DataFrame.")

    original_df = df.copy()  # preserve original for reset

    bd = cs.A_BOLD
    curcol = lambda colorname: getattr(cs, f'COLOR_{colorname.upper()}', cs.COLOR_BLACK)

    try:
        import pyperclip
        cboard = pyperclip
    except ImportError:
        cboard = None

    cm = cm or {
        'bg': 'black',
        'fga': [
            ('white',  'black'),   # normal text
            ('yellow', 'blue'),    # headers & row labels
            ('black',  'cyan')     # highlighted cell
        ]
    }


    def ln(dfi, df):
        for name, var in dfi.items():
            if id(var) == id(df):
                return name
        return "???"

    global cclip
    cclip = None

    def v(s, df):
        global cclip
        nonlocal original_df

        blink = lambda s, clr: [
            s.bkgd(' ', cs.color_pair(i % 2 + 1)) or clr() or cs.napms(100)
            for i in range(5)
        ] + [s.bkgd(' ', cs.color_pair(1)) or clr()]

        def az(y, x, str_to_add, *args, **kwargs):
            if 0 <= y < h and 0 <= x < w and 0 <= x + len(str_to_add) <= w:
                s.addstr(y, x, str_to_add, *args, **kwargs)

        cls = s.clear
        clr = s.refresh

        cs.start_color()
        [cs.init_pair(i + 1, curcol(fg), curcol(bg)) for i, (fg, bg) in enumerate(cm['fga'])]
        s.bkgd(' ', cs.color_pair(1))
        cs.curs_set(0)

        # Navigation and selection
        r = c = cr = cc = 0
        sm = False
        msg = ""

        while True:
            cls()
            h, w = s.getmaxyx()
            should_exit = False

            # Clamp navigation
            r = max(0, min(r, len(df) - h + 2))
            c = max(0, min(c, len(df.columns) - 1))
            cr = max(0, min(cr, h - 3))
            cc = max(0, min(cc, w - 11))

            vdf = df.iloc[r:r + h - 1, c:c + w - 10]

            mw = 0
            if not vdf.empty:
                mw = min(
                    w - 10,
                    max(
                        vdf.astype(str).applymap(len).max().max(),
                        max(map(len, map(str, vdf.columns)))
                    )
                )

            # Header
            az(0, 0, "↑→ SiQ", cs.color_pair(2) | bd)
            az(0, 3, "S", cs.color_pair(1 if sm else 2) | bd)
            col_headers = ':'.join([f'{x:>{mw}}' for x in df.columns[c:c + w - 10]])
            az(0, 6, col_headers[:w - 6], cs.color_pair(2) | bd)

            # Data
            for i in range(1, h - 2):
                if r + i - 1 < len(df):
                    az(i, 0, f"{df.index[r + i - 1]:<5}:", cs.color_pair(2) | bd)
                    row_data = '|'.join(
                        [f'{x:>{mw}}' for x in df.iloc[r + i - 1, c:c + w - 10].astype(str).values]
                    )
                    az(i, 6, row_data[:w - 6])

            # Highlight cell
            if sm:
                try:
                    cell_data = f"{df.iat[r + cr, c + cc]:>{mw}}"
                    az(cr + 1, cc * (mw + 1) + 6, cell_data[:w - 6], cs.color_pair(3) | bd)
                except Exception:
                    pass

            # Command hints and messages
            az(h - 2, 0, "[↑↓←→] Move  [/] Search  [f] Filter  [S] Sort  [x] Reset  [i] Info  [d] Stats  [q] Quit", cs.color_pair(2))
            if msg:
                az(h - 1, 0, msg[:w - 1], cs.color_pair(2))
                msg = ""

            clr()
            k = s.getch()

            # --- Navigation ---
            if k == cs.KEY_DOWN and (not sm and r < len(df) - h + 2 or sm and cr < min(h - 3, len(vdf) - 1)):
                r, cr = (r + 1, cr) if not sm else (r, cr + 1)
            elif k == cs.KEY_UP and (not sm and r > 0 or sm and cr > 0):
                r, cr = (r - 1, cr) if not sm else (r, cr - 1)
            elif k == cs.KEY_RIGHT and (not sm and c < df.shape[1] - 1 or sm and cc < min(w - 11, vdf.shape[1] - 1)):
                c, cc = (c + 1, cc) if not sm else (c, cc + 1)
            elif k == cs.KEY_LEFT and (not sm and c > 0 or sm and cc > 0):
                c, cc = (c - 1, cc) if not sm else (c, cc - 1)

            # --- Quit ---
            elif k == ord('q'):
                break

            # --- Toggle Selection Mode ---
            elif k == ord('s'):
                sm = not sm
                cr, cc = 0, 0

            # --- Info ---
            elif k == ord('i'):
                cls()
                if sm:
                    vl = df.iat[r + cr, c + cc]
                    vlt = type(vl).__name__
                    az(h // 2 - 2, w // 2 - 15, f"Pos: ({r + cr}, {c + cc})", cs.color_pair(2) | bd)
                    az(h // 2 - 1, w // 2 - 15, f"Val: {vl}", cs.color_pair(2) | bd)
                    az(h // 2, w // 2 - 15, f"Type: {vlt}", cs.color_pair(2) | bd)
                else:
                    dfn = ln(dfi, df)
                    az(h // 2 - 1, w // 2 - 15, f"Shape: {df.shape}", cs.color_pair(2) | bd)
                    az(h // 2, w // 2 - 15, f"Name: {dfn}", cs.color_pair(2) | bd)
                clr()
                s.getch()

            # --- Describe ---
            elif k == ord('d'):
                cls()
                stats = df.describe().astype(str) if not sm else df.iloc[:, c + cc].describe().astype(str)
                stats_str = str(stats).split("\n")
                az(0, 0, "Descriptive Stats", cs.color_pair(2) | bd)
                for idx, line in enumerate(stats_str):
                    az(idx + 1, 0, line[:w], cs.color_pair(2))
                clr()
                s.getch()

            # --- Search ---
            elif k == ord('/'):
                cs.echo()
                s.addstr(h - 1, 0, "Search: ")
                query = s.getstr(h - 1, 8).decode('utf-8')
                cs.noecho()
                if query:
                    mask = df.astype(str).apply(lambda col: col.str.contains(query, case=False, na=False))
                    df_search = df[mask.any(axis=1)]
                    if not df_search.empty:
                        df = df_search.reset_index(drop=True)
                        r = 0
                        msg = f"Filtered {len(df)} rows matching '{query}'"
                    else:
                        msg = f"No matches for '{query}'"

            # --- Filter ---
            elif k == ord('f'):
                cs.echo()
                s.addstr(h - 1, 0, "Filter (e.g. `Age` > 30, `sex`=='male'): ")
                expr = s.getstr(h - 1, 23).decode('utf-8')
                cs.noecho()
                if expr:
                    try:
                        df_filter = df.query(expr)
                        if not df_filter.empty:
                            df = df_filter.reset_index(drop=True)
                            r = 0
                            msg = f"Filtered {len(df)} rows with '{expr}'"
                        else:
                            msg = f"No rows matched '{expr}'"
                    except Exception as e:
                        msg = f"Invalid filter: {e}"

            # --- Sort ---
            elif k == ord('S'):
                cs.echo()
                s.addstr(h - 1, 0, "Sort by column: ")
                colname = s.getstr(h - 1, 18).decode('utf-8')
                cs.noecho()
                if colname in df.columns:
                    df = df.sort_values(by=colname, ascending=True, ignore_index=True)
                    msg = f"Sorted by {colname}"
                    r = 0
                else:
                    msg = f"Column '{colname}' not found"

            # --- Reset ---
            elif k == ord('x'):
                df = original_df.copy()
                msg = "Reset to original DataFrame"
                r = 0

            # --- Copy commands ---
            elif k in [ord('V'), ord('v')] and sm:
                cclip = str(df.iat[r + cr, c + cc])
                blink(s, clr)
            elif k in [ord('R'), ord('r')] and sm:
                cclip = df.iloc[r + cr, :].to_csv(index=False)
                blink(s, clr)
            elif k in [ord('C'), ord('c')] and sm:
                cclip = df.iloc[:, c + cc].to_csv(index=False)
                blink(s, clr)
            elif k in [ord('A'), ord('a')]:
                cclip = df.to_csv(index=False)
                blink(s, clr)

            if should_exit:
                break


    if cs.isendwin():
        # curses is off → start a new wrapper
        cs.wrapper(v, df)
    else:
        # curses active → reuse stdscr
        v(cs.stdscr, df) if hasattr(cs, "stdscr") else cs.wrapper(v, df)

    if cclip and cboard:
        cboard.copy(cclip)

    return df

def delver_dataframe_viewer(obj, ctx=None):
    """
    Delver-compatible entry point.
    Accepts DataFrame, numpy array, or CSV path.
    Returns the (possibly filtered/sorted) DataFrame to DelveContext.
    """
    import curses
    df = idf(obj)  # opens its own curses.wrapper

    # If inside a delver context, attach the DataFrame as the next object
    if ctx is not None:
        ctx.return_value = df
        return ctx
    else:
        return df



if __name__ == "__main__":
    import seaborn as sns

    calccols = {
        'bg': 'black',
        'fga': [
            ('green', 'black'),
            ('black', 'green'),
            ('black', 'white')
        ]
    }

    try:
        datasets = sns.get_dataset_names()
    except:
        print("Could not retrieve the list of available datasets from Seaborn.")
        datasets = []

    for dataset_name in datasets:
        try:
            # Load the dataset
            locals()[dataset_name] = sns.load_dataset(name=dataset_name)
            
            # Call the idf function to inspect the DataFrame
            print(f"\n\nInspecting the dataset: {dataset_name}")
            idf(locals()[dataset_name], cm=calccols)
            
        except Exception as e:
            print(f"An error occurred while loading or inspecting the dataset {dataset_name}: {str(e)}")

