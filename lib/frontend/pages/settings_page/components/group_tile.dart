part of '../settings_page.dart';

/// [GroupedTile] groups related settings items into an MD3 tonal surface card
/// with an optional section header and inset dividers.
class GroupedTile extends StatelessWidget {
  final List<Widget> children;
  final String? title;

  const GroupedTile({required this.children, this.title, super.key});

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (title != null)
          Padding(
            padding: const EdgeInsets.only(
              left: AppSpacing.md,
              bottom: AppSpacing.xs,
            ),
            child: Text(
              title!,
              style: textTheme.labelLarge?.copyWith(
                color: colorScheme.primary,
                fontWeight: FontWeight.w600,
              ),
            ),
          ),
        Card(
          color: colorScheme.surfaceContainerLow,
          clipBehavior: Clip.antiAlias,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(AppRadii.medium),
          ),
          child: Column(
            children: List.generate(children.length * 2 - 1, (index) {
              if (index.isOdd) {
                return const Divider(height: 1, indent: 56);
              }
              return children[index ~/ 2];
            }),
          ),
        ),
      ],
    );
  }
}
