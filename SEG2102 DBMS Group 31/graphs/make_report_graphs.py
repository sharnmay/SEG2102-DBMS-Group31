"""Rebuild the Results and Discussion graphs with pandas.

Run from Command Prompt in this folder:
    python make_report_graphs.py

Needs pandas and matplotlib (python -m pip install pandas matplotlib).
Search and write graphs: each point is the median of the measured runs,
and whiskers show the 25th to 75th percentiles.
CPU graph: each point is the median of three 15-second CPU windows.
"""
import matplotlib.pyplot as plt
import pandas as pd

COLOURS = {"A": "royalblue", "B": "darkorange", "C": "limegreen"}
MARKERS = {"A": "o", "B": "s", "C": "^"}
NAMES = {"A": "Collection A (baseline)",
         "B": "Collection B (category index)",
         "C": "Collection C (compound index)"}
SIZES = [10000, 100000, 500000]
SIZE_LABELS = ["10k", "100k", "500k"]

READ_QUERIES = {
    "category_C00": "Common category",
    "category_C09": "Rare category",
    "price_narrow": "Narrow price range",
    "price_broad": "Broad price range",
    "sorted_C00": "Cheapest first, common category",
    "sorted_C09": "Cheapest first, rare category",
}
WRITE_OPERATIONS = {
    "insert": "Insert 200 products",
    "price_update": "Update 200 prices",
}

plt.rcParams.update({"text.color": "black", "axes.labelcolor": "black",
                     "xtick.color": "black", "ytick.color": "black",
                     "font.size": 11})

# Median, 25th and 75th percentile for every size / operation / collection
runs = pd.read_csv("benchmark_measured_runs.csv")
summary = runs.groupby(["operation", "design", "size"])["elapsed_ms"].agg(
    median="median",
    q1=lambda x: x.quantile(0.25),
    q3=lambda x: x.quantile(0.75),
)
summary.round(3).to_csv("graph_values_median_and_quartiles.csv")


def draw_panel(ax, operation, title, log_scale):
    for offset, design in zip([-0.04, 0, 0.04], "ABC"):
        data = summary.loc[(operation, design)].reindex(SIZES)
        data.index = [i + offset for i in range(len(SIZES))]  # small shift so whiskers do not overlap
        whiskers = [data["median"] - data["q1"], data["q3"] - data["median"]]
        data["median"].plot(ax=ax, yerr=whiskers, logy=log_scale, capsize=4,
                            color=COLOURS[design], marker=MARKERS[design],
                            markersize=7, linewidth=2, label=NAMES[design])
    ax.set_title(title, loc="left", fontweight="bold")
    ax.set_xticks(range(len(SIZES)), SIZE_LABELS)
    ax.set_xlim(-0.3, len(SIZES) - 0.7)
    ax.grid(axis="y", color="lightgrey")
    ax.spines[["top", "right"]].set_visible(False)


def make_figure(operations, y_label, log_scale, filename):
    rows = len(operations) // 2
    fig, axes = plt.subplots(rows, 2, figsize=(11, 2.6 + 2.9 * rows))
    for ax, (operation, title) in zip(axes.flat, operations.items()):
        draw_panel(ax, operation, title, log_scale)
        if log_scale:
            ax.set_ylim(0.4, 2000)
            ax.set_yticks([1, 10, 100, 1000], ["1", "10", "100", "1000"])
        else:
            ax.set_ylim(0, 60)
            ax.set_yticks([0, 15, 30, 45, 60])
    handles, labels = axes.flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False)
    fig.supylabel(y_label)
    fig.supxlabel("Catalogue size (products)")
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(filename, dpi=300)
    plt.close(fig)


make_figure(READ_QUERIES, "Median search time (ms, logarithmic scale)", True,
            "Search_Time_by_Catalogue_Size.png")
make_figure(WRITE_OPERATIONS, "Median time per 200 writes (ms)", False,
            "Write_Time_by_Catalogue_Size.png")


# Bar chart: median search time for each query at 500,000 products
bars = summary["median"].unstack("design").xs(500000, level="size")
bars = bars.reindex(list(READ_QUERIES)).rename(index=READ_QUERIES, columns=NAMES)
bars.index = ["Common\ncategory", "Rare\ncategory", "Narrow\nprice range",
              "Broad\nprice range", "Cheapest first,\ncommon category",
              "Cheapest first,\nrare category"]  # two-line labels
ax = bars.plot.bar(figsize=(11, 5.5), logy=True, rot=0, width=0.8,
                   color=list(COLOURS.values()))
ax.set_ylim(1, 2000)
ax.set_yticks([1, 10, 100, 1000], ["1", "10", "100", "1000"])
ax.set_ylabel("Median search time (ms, logarithmic scale)")
ax.set_xlabel("Search at 500,000 products")
narrow = bars.index.get_loc("Narrow\nprice range")
ax.text(narrow, bars.iloc[narrow, 1] * 1.15, f"{bars.iloc[narrow, 1]:.0f}", ha="center")
ax.text(narrow + 0.27, bars.iloc[narrow, 2] * 1.15, f"{bars.iloc[narrow, 2]:.1f}", ha="center")
ax.grid(axis="y", color="lightgrey")
ax.set_axisbelow(True)
ax.spines[["top", "right"]].set_visible(False)
ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.15), ncol=3, frameon=False)
plt.tight_layout()
plt.savefig("Search_Time_at_500k_Products.png", dpi=300)
plt.close()

# Line chart: server CPU time per search, median of three windows
cpu_runs = pd.read_csv("benchmark_cpu_runs.csv")
cpu = cpu_runs.groupby(["query", "design", "size"])["cpu_ms_per_search"].median()
cpu.round(3).to_csv("cpu_values_median.csv")

fig, axes = plt.subplots(1, 2, figsize=(11, 5), sharey=True)
for ax, (query, title) in zip(axes, {"common_category": "Common category",
                                     "narrow_price": "Narrow price range"}.items()):
    table = cpu[query].unstack("design").reindex(SIZES).rename(columns=NAMES)
    table.index = SIZE_LABELS
    for design, name in NAMES.items():
        table[name].plot(ax=ax, logy=True, color=COLOURS[design], marker=MARKERS[design],
                         markersize=7, linewidth=2, label=name)
    ax.set_title(title, loc="left", fontweight="bold")
    ax.set_xticks(range(len(SIZES)), SIZE_LABELS)
    ax.set_xlim(-0.3, len(SIZES) - 0.7)
    ax.set_ylim(0.1, 2000)
    ax.set_yticks([0.1, 1, 10, 100, 1000], ["0.1", "1", "10", "100", "1000"])
    ax.grid(axis="y", color="lightgrey")
    ax.spines[["top", "right"]].set_visible(False)
handles, labels = axes[0].get_legend_handles_labels()
fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False)
fig.supylabel("Server CPU ms per search (logarithmic scale)")
fig.supxlabel("Catalogue size (products)")
fig.tight_layout(rect=(0, 0, 1, 0.93))
fig.savefig("CPU_Time_by_Catalogue_Size.png", dpi=300)
plt.close(fig)

print("Saved all four graphs and the value tables")
