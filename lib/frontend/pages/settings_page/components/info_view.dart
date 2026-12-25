part of '../settings_page.dart';

/// [InfoView] displays application information loaded from "assets/lang/appInfo.json".
class InfoView extends StatefulWidget {
  const InfoView({super.key});

  @override
  InfoViewState createState() => InfoViewState();
}

class InfoViewState extends State<InfoView> {
  Map<String, List<dynamic>>? data;

  @override
  void initState() {
    super.initState();
    _loadJson();
  }

  Future<void> _loadJson() async {
    final jsonString = await rootBundle.loadString('assets/lang/appInfo.json');
    final Map<String, List<dynamic>> jsonData = Map<String, List<dynamic>>.from(
      jsonDecode(jsonString),
    );

    if (!mounted) return;
    setState(() {
      data = jsonData;
    });
  }

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    if (data == null) {
      return Scaffold(
        appBar: AppBar(title: const Text('Software information')),
        body: const Center(child: CircularProgressIndicator()),
      );
    }

    return Scaffold(
      appBar: AppBar(title: const Text('Software information')),
      body: LayoutBuilder(
        builder: (context, constraints) {
          final horizontalPadding = AppBreakpoints.pageHorizontalPadding(
            constraints.maxWidth,
          );

          return Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(
                maxWidth: AppBreakpoints.contentMaxWidth,
              ),
              child: ListView.separated(
                padding: EdgeInsets.fromLTRB(
                  horizontalPadding,
                  AppSpacing.md,
                  horizontalPadding,
                  AppSpacing.xl + MediaQuery.paddingOf(context).bottom,
                ),
                itemCount: data!.entries.length,
                separatorBuilder:
                    (_, __) => const SizedBox(height: AppSpacing.md),
                itemBuilder: (context, index) {
                  final entry = data!.entries.elementAt(index);
                  final title = entry.key;
                  final contentLines = entry.value;

                  return Card(
                    color: colorScheme.surfaceContainerLow,
                    child: Padding(
                      padding: const EdgeInsets.all(AppSpacing.md),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            title,
                            style: textTheme.titleMedium?.copyWith(
                              color: colorScheme.primary,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          const SizedBox(height: AppSpacing.xs),
                          for (final line in contentLines)
                            if (line.toString().isEmpty)
                              const SizedBox(height: AppSpacing.xs)
                            else
                              Padding(
                                padding: const EdgeInsets.only(
                                  bottom: AppSpacing.xxs,
                                ),
                                child: Text(
                                  line.toString(),
                                  style: textTheme.bodyMedium?.copyWith(
                                    color: colorScheme.onSurfaceVariant,
                                  ),
                                ),
                              ),
                        ],
                      ),
                    ),
                  );
                },
              ),
            ),
          );
        },
      ),
    );
  }
}
