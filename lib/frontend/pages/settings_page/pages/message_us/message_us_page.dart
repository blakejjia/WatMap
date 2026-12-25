import 'package:material_ui/material_ui.dart';
import 'package:watmap/backend/services/github_issue_service.dart';
import 'package:watmap/frontend/theme/app_theme.dart';
import 'package:watmap/main.dart';

part 'components/input_field.dart';

class MessageUsPage extends StatelessWidget {
  const MessageUsPage({super.key});

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    return Scaffold(
      appBar: AppBar(title: const Text('Message us')),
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
              child: ListView(
                padding: EdgeInsets.fromLTRB(
                  horizontalPadding,
                  AppSpacing.md,
                  horizontalPadding,
                  AppSpacing.xl + MediaQuery.paddingOf(context).bottom,
                ),
                children: [
                  Text(
                    'If you have any feedback, bug report, or suggestion, fill out the form below to open a prefilled GitHub issue on blakejjia/WatMap.',
                    style: textTheme.bodyLarge?.copyWith(
                      color: colorScheme.onSurfaceVariant,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.lg),
                  const _InputField(),
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}
